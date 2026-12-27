- **The order of a bank statement's lines no longer changes what is left unmatched.** With several lines of one amount,
  a statement printed newest first could leave a different line than the same one printed oldest first, in the
  assistant's comparison and in the month-end close. Property tests now hold every match to this, and to using each
  line once, adding up on each side and staying on its own bank account.
