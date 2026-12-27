
"""Verify the bundled desktop engine with a synthetic accounting workflow.

Starts the packaged engine, creates a temporary workspace, imports a
balanced synthetic ledger, and verifies the financial overview.
"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path


STARTUP_TIMEOUT = 60
VERIFICATION_TIMEOUT = 120
KEYGEN_TIMEOUT = 10
API_TIMEOUT = 10
UPLOAD_TIMEOUT = 15


def request_timeout(deadline, maximum):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(
            f"Bundled engine verification exceeded its "
            f"{VERIFICATION_TIMEOUT}-second time budget."
        )
    return min(maximum, remaining)


def api_request(base_url, token, method, path, body=None, *, deadline):
    """Send an authenticated JSON request to the local engine."""

    data = None
    headers = {"Authorization": f"Bearer {token}"}

    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        f"{base_url}{path}",
        data=data,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=request_timeout(deadline, API_TIMEOUT),
        ) as response:
            result = response.read()
            return json.loads(result.decode("utf-8")) if result else None

    except urllib.error.HTTPError as error:
        response_body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"API request failed ({error.code}) for {path}: {response_body}"
        ) from error


def upload_ledger(base_url, token, workspace_id, csv_data, deadline):
    """Upload the synthetic CSV ledger."""

    boundary = "----DeskEngineVerificationBoundary"

    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; '
        'filename="synthetic-ledger.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + csv_data + (
        f"\r\n--{boundary}--\r\n"
    ).encode("utf-8")

    request = urllib.request.Request(
        f"{base_url}/api/w/{workspace_id}/cost-centres/ledger/upload",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=request_timeout(deadline, UPLOAD_TIMEOUT),
        ) as response:
            return json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        response_body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Ledger upload failed ({error.code}): {response_body}"
        ) from error


def create_synthetic_ledger(verification_month):
    """Create a balanced ledger with known revenue and expenses."""

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Date",
        "Entry",
        "Type",
        "Account code",
        "Account",
        "Account class",
        "Debit",
        "Credit",
        "Description",
        "Party",
        "Cost centre tags",
    ])

    current_date = verification_month.isoformat()

    # Entry 1: Receive 500 in sales revenue.
    writer.writerow([
        current_date, "SALE-001", "Invoice",
        "1010", "Bank", "Asset", 500, 0,
        "Synthetic sales receipt", "", "",
    ])
    writer.writerow([
        current_date, "SALE-001", "Invoice",
        "4000", "Sales Revenue", "Income", 0, 500,
        "Synthetic sales revenue", "", "",
    ])

    # Entry 2: Pay 100 in operating expenses.
    writer.writerow([
        current_date, "EXP-001", "Expense",
        "6000", "Operating Expense", "Expense", 100, 0,
        "Synthetic operating expense", "", "",
    ])
    writer.writerow([
        current_date, "EXP-001", "Expense",
        "1010", "Bank", "Asset", 0, 100,
        "Synthetic expense payment", "", "",
    ])

    return output.getvalue().encode("utf-8")


def stop_engine(process):
    """Stop the bundled engine and wait for it to exit."""

    if process is None or process.poll() is not None:
        return

    process.terminate()

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def start_engine(engine_path, data_dir, log_path, deadline):
    """Start the bundled engine and wait for DESK_READY."""

    if sys.platform == "win32" and not engine_path.exists():
        engine_path = engine_path.with_suffix(".exe")

    if not engine_path.is_file():
        raise FileNotFoundError(
            f"Engine executable not found: {engine_path}"
        )

    master_key = subprocess.check_output(
        [str(engine_path), "keygen"],
        text=True,
        timeout=request_timeout(deadline, KEYGEN_TIMEOUT),
    ).strip()

    local_token = subprocess.check_output(
        [str(engine_path), "keygen"],
        text=True,
        timeout=request_timeout(deadline, KEYGEN_TIMEOUT),
    ).strip()

    env = os.environ.copy()
    env.update({
        "DESK_MASTER_KEY": master_key,
        "DESK_LOCAL_TOKEN": local_token,
        "DESK_MODE": "desktop",
        "DESK_DATA_DIR": str(data_dir),
    })

    log_file = log_path.open("w", encoding="utf-8")
    process = None
    ready = False

    try:
        process = subprocess.Popen(
            [str(engine_path), "serve"],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=env,
        )

        startup_deadline = min(
            deadline,
            time.monotonic() + STARTUP_TIMEOUT,
        )

        while time.monotonic() < startup_deadline:
            if process.poll() is not None:
                raise RuntimeError(
                    "Bundled engine exited before becoming ready."
                )

            log_file.flush()
            log = log_path.read_text(
                encoding="utf-8", errors="replace"
            )

            for line in log.splitlines():
                if line.startswith("DESK_READY "):
                    port = int(line.split()[1])
                    ready = True
                    return process, log_file, local_token, port

            time.sleep(0.5)

        if time.monotonic() >= deadline:
            request_timeout(deadline, STARTUP_TIMEOUT)

        raise TimeoutError(
            f"Bundled engine did not become ready within "
            f"{STARTUP_TIMEOUT} seconds."
        )
    finally:
        if not ready:
            try:
                stop_engine(process)
            finally:
                log_file.close()


def verify_workflow(base_url, token, verification_month, deadline):
    """Create a workspace, import a ledger, and verify its figures."""

    month = verification_month.strftime("%Y-%m")

    # Create a workspace with an explicit timezone.
    workspace_result = api_request(
        base_url,
        token,
        "POST",
        "/api/workspaces",
        {
            "name": "Synthetic Verification Workspace",
            "base_currency": "USD",
            "country": "US",
            "fiscal_year_start_month": 1,
            "accounting_framework": "IFRS",
            "timezone": "America/New_York",
        },
        deadline=deadline,
    )

    workspace = workspace_result.get("workspace", workspace_result)
    workspace_id = workspace.get("id") or workspace_result.get("workspace_id")

    if not workspace_id:
        raise AssertionError(
            f"Workspace ID missing from response: {workspace_result}"
        )

    # Import the invented ledger.
    imported = upload_ledger(
        base_url,
        token,
        workspace_id,
        create_synthetic_ledger(verification_month),
        deadline,
    )

    if imported.get("unbalanced_count") != 0:
        raise AssertionError(
            f"Ledger contains unbalanced entries: {imported}"
        )

    if imported.get("lines") != 4:
        raise AssertionError(
            f"Expected 4 ledger lines, got: {imported.get('lines')}"
        )

    dataset = imported.get("dataset", {})
    dataset_id = dataset.get("id")

    if not dataset_id:
        raise AssertionError(
            f"Dataset ID missing from import response: {imported}"
        )

    # Explicitly assign the roles used by the financial overview.
    api_request(
        base_url,
        token,
        "PUT",
        f"/api/w/{workspace_id}/analysis/roles",
        {
            "dataset_id": dataset_id,
            "items": [
                {"key": "1010|Bank", "role": "cash"},
                {"key": "4000|Sales Revenue", "role": "revenue"},
                {"key": "6000|Operating Expense", "role": "opex"},
            ],
        },
        deadline=deadline,
    )

    # Select the imported dataset as the workspace ledger.
    api_request(
        base_url,
        token,
        "PUT",
        f"/api/w/{workspace_id}/analysis/ledger",
        {"dataset_id": dataset_id},
        deadline=deadline,
    )

    # Read the financial overview for the month containing our entries.
    overview = api_request(
        base_url,
        token,
        "GET",
        f"/api/w/{workspace_id}/overview?month={month}",
        deadline=deadline,
    )

    headline = overview.get("headline", {})

    revenue = headline.get("revenue", {}).get("value")
    expenses = headline.get("expenses", {}).get("value")
    net_profit = headline.get("net_profit", {}).get("value")

    expected = {
        "revenue": 500.0,
        "expenses": 100.0,
        "net_profit": 400.0,
    }

    actual = {
        "revenue": revenue,
        "expenses": expenses,
        "net_profit": net_profit,
    }

    for name, expected_value in expected.items():
        actual_value = actual[name]

        if actual_value is None or abs(actual_value - expected_value) > 0.01:
            raise AssertionError(
                f"{name} mismatch: expected {expected_value}, "
                f"got {actual_value}. Full overview: {overview}"
            )

    print("Bundled engine verification passed.")
    print(f"Workspace: {workspace_id}")
    print(f"Imported ledger lines: {imported['lines']}")
    print(f"Revenue: {revenue}")
    print(f"Expenses: {expenses}")
    print(f"Net profit: {net_profit}")



def main():
    if len(sys.argv) != 2:
        print(
            "Usage: python packaging/verify_bundle.py "
            "dist/desk-engine/desk-engine",
            file=sys.stderr,
        )
        return 2

    engine_path = Path(sys.argv[1]).resolve()
    verification_month = date.today().replace(day=1)
    deadline = time.monotonic() + VERIFICATION_TIMEOUT

    process = None
    log_file = None

    with tempfile.TemporaryDirectory(
        prefix="desk-engine-verification-"
    ) as temporary_directory:
        temporary_path = Path(temporary_directory)
        data_dir = temporary_path / "data"
        data_dir.mkdir()
        log_path = temporary_path / "engine.log"

        try:
            process, log_file, token, port = start_engine(
                engine_path,
                data_dir,
                log_path,
                deadline,
            )

            verify_workflow(
                f"http://127.0.0.1:{port}",
                token,
                verification_month,
                deadline,
            )

        except Exception as error:
            print(
                f"Bundled engine verification failed: {error}",
                file=sys.stderr,
            )

            if log_path.exists():
                print("\n--- Engine log ---", file=sys.stderr)
                print(
                    log_path.read_text(
                        encoding="utf-8",
                        errors="replace",
                    ),
                    file=sys.stderr,
                )
                print("--- End engine log ---", file=sys.stderr)

            return 1

        finally:
            try:
                stop_engine(process)
            finally:
                if log_file is not None:
                    log_file.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
