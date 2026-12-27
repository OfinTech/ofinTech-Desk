"""Tool calls a small local model writes badly: the form is repaired, a value is never supplied.

What this guards. llama3.1 puts lists and numbers in quotes in most of its calls, and a call was refused for it although
every value was there. Now the quotes come off, single quotes and a comma before a closing bracket are read, and
anything else (a missing argument, a call cut off half-way, "USD 1.00" for a rate) goes back to the model once with
the reason. A second wrong call of the same tool ends the run, which says that the model could not call it.

The recorded calls are in fixtures/local_model_tool_calls.json, with how they were taken.
"""

from __future__ import annotations

import asyncio
import json
import time
import unittest
from pathlib import Path

import httpx2 as httpx

from desk_engine.agent.tools import Tool, ToolContext, ToolOutput, schema, validate_args
from desk_engine.llm.arguments import INVALID, fit_arguments, parse_arguments
from desk_engine.llm.base import ChatMessage, complete
from desk_engine.llm.openai_compat import OpenAICompatible

from .helpers import Harness, Router, sse

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "local_model_tool_calls.json").read_text("utf-8"))["calls"]
RATE = {"amount": 1250.5, "rate": 0.2, "amount_includes_tax": True}


def call(name: str, arguments: str) -> httpx.Response:
    """A reply with one call, its arguments handed on as the model wrote them, in two pieces."""
    half = len(arguments) // 2
    return sse([{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c", "function": {"name": name, "arguments": ""}}]}}]},
                *({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": part}}]}}]}
                  for part in (arguments[:half], arguments[half:])),
                {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}])


class Form(unittest.TestCase):
    def test_quotes_and_trailing_commas_are_read_and_the_words_inside_a_text_are_not_touched(self) -> None:
        same = {"a": 'say "hi", it\'s [ok,]', "b": [1, 2]}
        for text in ('{"a": "say \\"hi\\", it\'s [ok,]", "b": [1, 2,],}',
                     "{'a': 'say \"hi\", it\\'s [ok,]', 'b': [1, 2]}",
                     json.dumps(json.dumps(same))):
            self.assertEqual(parse_arguments(text), (same, True), text)
        self.assertEqual(parse_arguments(json.dumps(same)), (same, False))

    def test_a_call_without_arguments_is_an_empty_object(self) -> None:
        for text in ("", "{}", "null"):
            self.assertEqual(parse_arguments(text), ({}, False))

    def test_what_is_cut_off_or_is_no_object_is_not_completed(self) -> None:
        for text in ('{"amount": 1250.5, "rate": 0.', '{"amount": 1250.5', "[1, 2]", "7", "{'a': 'Bob's'}",
                     '{"values": [0.08, 1/1.08]}', '{"a":,}', "calc_vat(0.2)"):
            self.assertEqual(parse_arguments(text), ({INVALID: text}, False), text)

    def test_a_long_call_that_is_cut_off_does_not_hold_the_engine(self) -> None:
        report = 'He said "yes" to it. ' * 3500
        for text in (json.dumps({"text": report})[:-5], json.dumps({"text": report})[:-5] + "\\",
                     json.dumps(json.dumps({"text": report}))[:-9], "{'text': '" + "it\\'s said, " * 7000):
            started = time.perf_counter()
            self.assertEqual(parse_arguments(text), ({INVALID: text[:2000]}, False))
            self.assertLess(time.perf_counter() - started, 2)

    def test_quotes_come_off_only_what_the_schema_says_is_no_text(self) -> None:
        def fit(kind: object, value: object) -> object:
            return fit_arguments({"type": "object", "properties": {"x": {"type": kind}}}, {"x": value})[0]["x"]

        self.assertEqual(fit("number", " -1.5e3 "), -1500.0)
        self.assertIs(fit("boolean", "False"), False)
        self.assertEqual(fit(["array", "null"], "['a', 'b']"), ["a", "b"])
        for kind, text in (("string", "0012"), (["string", "number"], "5"), ("number", "1,200"), ("number", "6.5%"),
                           ("number", "007"), ("number", "USD 1.00"), ("number", ""), ("boolean", "yes"),
                           ("array", "1, 2"), ("array", "[1, 2"), (None, "5")):
            self.assertEqual(fit(kind, text), text, (kind, text))


class Recorded(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Harness()
        self.addCleanup(self.h.close)

    def test_each_recorded_call_is_repaired_or_refused_and_no_value_is_made_up(self) -> None:
        self.assertEqual({c["model"] for c in RECORDED}, {"llama3.1:latest", "qwen2.5:0.5b"})
        for c in RECORDED:
            with self.subTest(c["model"], tool=c["tool"], arguments=c["arguments"][:80]):
                model = OpenAICompatible(label="Own server", base_url="https://local.test/v1", api_key=None, model="m",
                                         transport=httpx.MockTransport(lambda _r, c=c: call(c["tool"], c["arguments"])))
                got = asyncio.run(complete(model, [ChatMessage("user", c["asked"])])).tool_calls[0]
                schema = self.h.engine.tools.get_static(c["tool"]).parameters
                args, _ = fit_arguments(schema, got.arguments)
                self.assertEqual(not validate_args(schema, args) and INVALID not in args, c["repairable"])
                if c["repairable"]:     # the same characters, less quotes and spaces: nothing added, nothing lost
                    def bare(text: str) -> str:
                        return "".join(ch for ch in text if ch not in " \"'\\")
                    self.assertEqual(bare(json.dumps(args)), bare(c["arguments"]))


class Run(unittest.TestCase):
    def ask(self, *replies: httpx.Response | str, tool: Tool | None = None) -> dict:
        router = Router()
        self.h = Harness(router=router)
        self.addCleanup(self.h.close)
        if tool:
            self.h.engine.tools.add(tool)
        ws = self.h.setup_workspace()
        script = list(replies)

        def handle(request: httpx.Request) -> httpx.Response:
            if isinstance(script[0], str):
                self.h.llm.script = [script.pop(0)]
                return self.h.llm.handle(request)
            self.h.llm.calls.append(json.loads(request.content))
            return script.pop(0)

        router.add("POST", f"{self.h.llm.BASE}/chat/completions", handle)
        thread = self.h.api("POST", f"/api/w/{ws}/threads", json={})["id"]
        self.h.api("POST", f"/api/w/{ws}/threads/{thread}/messages", json={"text": "Net and tax in 1,250.50?"})
        return self.h.wait_run(thread)

    def counted(self) -> list[str]:
        return [ln for ln in self.h.engine.metrics.render().splitlines() if ln.startswith("desk_tool_call_form_total{")]

    def test_a_repaired_call_runs_and_is_stored_as_it_was_run(self) -> None:
        data = self.ask(call("calc_sales_tax", "{'amount': '1250.5', 'rate': '0.2', 'amount_includes_tax': 'true',}"),
                        "Net 1,042.08 and tax 208.42.")
        self.assertEqual(data["run"]["status"], "done")
        ran = next(m for m in data["messages"] if m["role"] == "tool")
        self.assertEqual((ran["payload"]["status"], ran["payload"]["arguments"]), ("ok", RATE))
        sent = self.h.llm.calls[1]["messages"]
        self.assertEqual([json.loads(m["tool_calls"][0]["function"]["arguments"]) for m in sent if m.get("tool_calls")], [RATE])
        self.assertEqual(self.counted(), ['desk_tool_call_form_total{model="fake-large",result="repaired"} 1'])

    def test_a_missing_argument_is_asked_for_once_and_never_filled_in(self) -> None:
        data = self.ask(call("calc_sales_tax", '{"amount": 1250.5, "amount_includes_tax": true}'),
                        call("calc_sales_tax", json.dumps(RATE)), "Net 1,042.08 and tax 208.42.")
        self.assertEqual(data["run"]["status"], "done")
        first, second = (m for m in data["messages"] if m["role"] == "tool")
        self.assertEqual((first["payload"]["status"], second["payload"]["status"]), ("error", "ok"))
        self.assertIn("Missing required argument: rate.", first["content"])
        self.assertNotIn("rate", first["payload"]["arguments"])
        self.assertEqual(self.counted(), ['desk_tool_call_form_total{model="fake-large",result="asked_again"} 1'])

    def test_a_call_cut_off_twice_ends_the_run_and_says_so(self) -> None:
        cut = '{"amount": 1250.5, "rate": 0.'
        data = self.ask(call("calc_sales_tax", cut), call("calc_sales_tax", cut), "never asked for")
        self.assertEqual(data["run"]["status"], "error")
        self.assertIn("The model fake-large could not call the tool calc_sales_tax", data["run"]["error"])
        self.assertIn("not valid JSON", data["run"]["error"])
        self.assertEqual(len(self.h.llm.calls), 2)
        # every call has a result, so that the conversation can go on
        self.assertEqual([m["payload"]["status"] for m in data["messages"] if m["role"] == "tool"], ["error", "error"])
        self.assertEqual(self.counted(), ['desk_tool_call_form_total{model="fake-large",result="asked_again"} 1',
                                          'desk_tool_call_form_total{model="fake-large",result="gave_up"} 1'])

    def test_a_good_call_in_between_starts_the_count_again(self) -> None:
        bad = '{"amount": 1250.5}'
        data = self.ask(call("calc_sales_tax", bad), call("calc_sales_tax", json.dumps(RATE)),
                        call("calc_sales_tax", bad), "Net 1,042.08 and tax 208.42.")
        self.assertEqual(data["run"]["status"], "done")

    def test_a_good_call_of_another_tool_does_not_start_it_again(self) -> None:
        bad = '{"amount": 1250.5}'
        data = self.ask(call("calc_sales_tax", bad), call("calc_growth", '{"values": [1, 2]}'),
                        call("calc_sales_tax", bad), "never asked for")
        self.assertEqual(data["run"]["status"], "error")
        self.assertEqual(len(self.h.llm.calls), 3)

    def test_a_person_approves_the_repaired_arguments(self) -> None:
        async def handler(_ctx: ToolContext, args: dict) -> ToolOutput:
            return ToolOutput(f"Noted {args}")

        tool = Tool("note_amount", "Writes an amount down.", schema({"amount": {"type": "number"}}, ["amount"]), handler,
                    effect="write")
        data = self.ask(call("note_amount", '{"amount": "12.5"}'), tool=tool)
        self.assertEqual(data["run"]["status"], "waiting_approval")
        row = self.h.engine.db.one("SELECT arguments FROM approvals")
        self.assertEqual(json.loads(row["arguments"]), {"amount": 12.5})
