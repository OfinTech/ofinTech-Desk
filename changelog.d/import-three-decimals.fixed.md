- **Amounts such as 400.253 are read with their three decimals when a file is imported in dinars or rials.** In a
  workspace in KWD, BHD, JOD or OMR, a file imported under Data or by the assistant whose amounts were all written that
  way was read a thousand times too large: 400.253 became 400,253. So was a cost centre's budget in Word or in text
  cells. Such an amount now counts as one with a decimal point there, unless a number in the file has a decimal comma. In
  a file with semicolons between the fields that also has numbers like 12,500, the more frequent of the two decides. In
  every currency the import preview now warns when it is not clear which mark is the decimal one, and says how the first
  such number was read. The warning, there and in the assistant's reply, also comes when such numbers outvoted a clear
  one. Other currencies are read as before. A file that was read wrongly before stays wrong until it is imported again.
