- **A tool call a local model writes badly is repaired or asked for again.** Quotes round a number, a list, or a true or
  false, single quotes and a comma before a closing bracket are put right, and the repaired call is what is stored, shown
  to an approver and run. A missing argument, a call cut off half-way or a value such as `USD 1.00` for a rate is never
  filled in: the model is told once what is wrong, and if its next reply gets the same tool wrong the run ends and says
  that the model could not call it. `desk_tool_call_form_total` counts each of these by model.
