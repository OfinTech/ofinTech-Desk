- **A second model for when the first provider is down.** Settings → Models → *Second model if the default is down*.
  When the default model's provider is out, rate-limited, times out or cannot be reached, and its retries are used
  up, an agent run goes on with the second model and stays on it for the rest of the run, also after an approval.
  The conversation says the run moved, and the answer and Settings → Usage name the model that wrote it. An error
  about the request itself (a bad key, a refused prompt, an unknown model) is never sent to another provider, nor is
  an answer of which text was already shown. The workspace's data boundary applies to the second model as to the
  first. Off unless a second model is named. For agent runs; the provider test and model refresh in Settings never
  use it (#246).
