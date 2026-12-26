- **The independent reviewer can be measured.** 42 invented files, half of them clean and half with one planted error
  whose place and kind are written down, go through the app's own builder and reviewer.
  `python -m tests.reviewer_eval --base-url <url> --model <model>` counts the errors a model finds and its false
  alarms, for each kind of error, and names the model, the date and the run. Every build runs the scoring with replies
  written by hand; they prove the scoring, and no model has been measured yet (`docs/FILES.md`, "Measuring the
  reviewer"; #248).
