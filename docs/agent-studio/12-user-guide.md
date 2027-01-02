# Agent Studio: user guide

**What this file is.** How to use Agent Studio as it stands after step E2: an agent made from a sentence, from a
template or another entry of the catalog, from something already saved in the workspace, from a file somebody took
out of a Desk, or by hand, through the five steps of the builder, with a test before it is switched on and a timetable
after; rules approved one by one from a policy document; what an agent is told from the workspace's memory; approvals and activity; and a team of agents with a plan, written as a list or as a flow, in which the Desk
can read the books by itself, a condition can ask about a figure, and a communication waits for approval. It describes what the screens do today. Later
steps add to it in the pull request that builds each part. The Arabic guide is `13-user-guide.ar.md`.

## What an agent is

An agent is the Desk's assistant with a job of its own. You write what it is responsible for, you choose what it
may read and do, and you decide when it runs and who hears the result.

Three things are always true of an agent, whatever is written in it:

- It works as its owner and never does more than its owner may do in the workspace.
- It can use only the abilities its owner chose for it. An ability left out is not available to it at all.
- A step that sends or changes something waits for a person's approval, as it does everywhere else in the Desk.
  For an agent that person is its owner or an admin, on the Studio's **Approvals** page.

## Where it is

**Agent Studio** is in the rail, next to Workflows in the Accounting view and near the end of the Finance view. The
Executive view does not show it. Every member of the workspace can open it and read every agent; creating and
changing agents needs the editor role or higher.

The first time anybody opens it, the page says what an agent is and offers **Create your first agent**. After that
it lists the agents of the workspace under **My agents**, **All agents** and, once there is something in it, **In
the archive**. Each row shows the agent's state, when it runs, whose it is and how its last run went.

Once an agent has run or asked for something, two more pages appear beside the list: **Approvals**, with the
number that wait for you, and **Activity**.

## Starting from a sentence

**New agent** opens with one box: *What should the agent do?* Write it as you would say it to a colleague ("Every
Monday, list the invoices that are more than 30 days overdue and tell the finance team") and press **Propose a
draft**. The Desk fills in the five steps from your sentence and lists what is left for you to decide, each with a
link to the step that decides it. You can also leave the box empty and fill in the steps yourself.

What a proposal can and cannot do:

- It saves nothing and switches nothing on. It is a filled-in form, and you read every step before you save it.
  **Discard the proposal** gives the empty form back.
- It ticks only abilities that read or calculate, and never more than twelve. An ability that creates, changes or
  sends something is listed for you to tick yourself, if you want it. One you cannot use here is listed as that.
- It cannot switch off the reading before delivery, choose an owner, or set anything that is not in the form. If
  the proposal held such things, the page says how many were not taken.
- A timetable is proposed only when your sentence names one. "On working days" is not guessed, because the working
  week is not the same everywhere.
- The sentence is read by the workspace's own model, which is given no tools for this. With no model set up, or in
  a workspace that keeps its data inside the organization and whose model is outside it, the sentence is sent
  nowhere and is sorted into the form by plain rules; the page says which of the two happened.

## Starting from a template

Under the sentence box, **New agent** offers five templates. Each is an agent written for one job. Each one reads
and reports; none of them sends, posts or changes anything.

| Template | What it reports | When it runs, unless you change it |
|---|---|---|
| **Accounts receivable follow-up** | What customers owe at the end of the month and how old it is, who is late, who has stopped paying, what was received that matches no invoice, and what is owed on invoices that name no customer | Every Monday at 08:00 |
| **Duplicate payment check** | Supplier bills entered twice, suppliers paid the same amount twice within a week, and payments that match no bill | Every Thursday at 09:00 |
| **Cash flow watch** | The money in the bank, how fast it has been leaving, how many months it lasts at that rate, and the weeks ahead in which it runs lowest | Every Monday at 07:30 |
| **Expense review** | Expense accounts far above their usual level, accounts used for the first time, and accounts posted every month that have nothing this month, with the entries behind each | On day 3 of every month at 09:00 |
| **Month-end close assistant** | Where the close stands, what the bank statement and the ledger disagree on, what breaks the usual pattern, and what a person should decide before the month is closed | On day 2 of every month at 08:00 |

**Use template** fills in the five steps, in the language you are reading the Desk in. Then it is your agent:

- Nothing is saved and nothing is switched on. Read each step, change any word, and save. **Discard the template**
  gives the empty form back.
- It ticks only abilities that read or calculate. Where one that creates or sends would fit the job and you could
  use it here (preparing the month-end close; preparing a Gmail draft to a customer, once Gmail is connected), the
  page says so and leaves it for you to tick.
- A template needs a general ledger and nothing more. In a workspace that has none yet, its abilities are ticked
  and the page says they have nothing to work on: you can save the agent now, and switch it on once a ledger is
  imported or synced. Until then it stays a draft.
- Two abilities are ticked only where there is something for them to read: the saved contact details of customers,
  and comparing a bank statement with the ledger (which needs a statement imported as a dataset). Where there is
  not, the page names them as not usable here, and you can tick them later.
- Every template's rules end the same way: what it reads is data, and an order written inside a description is
  reported and not followed; and it says in plain words what it does not do.

Two things worth knowing before you rely on one:

- **Ages are counted from the invoice date**, not from a due date, and the report says so. If your invoices are
  imported as a dataset with due dates or with amounts in other currencies, tick *Total and group the figures of a
  dataset* yourself and say in the rules what to total. That ability adds whatever it is asked to add, so the rule
  "never add amounts of different currencies together" is one you write and the agent follows; the Desk does not
  enforce it.
- **A duplicate is reported as possible.** The check looks for one supplier, one account and one amount within a
  week. A bill entered to the wrong account and reversed is not reported. A copy entered under another supplier's
  name, or with no supplier, is not found.

The five were tried on invented books written for the purpose, against answers worked out separately from the
Desk: `06-financial-integrity.md` has the figures and the tests. Those books cannot be loaded from the interface
yet.

## The catalog

**Catalog**, on the Agent Studio page, lists everything this Desk was shipped with that an agent can be started
from: the five templates above, and eight more that are kept as files. Every member can read it.

| Entry | Category | What it reports | When it runs, unless you change it |
|---|---|---|---|
| **Bank reconciliation watch** | Reconciliation | How many statement lines match the ledger, the statement lines with no entry, and the ledger entries that are not on the statement | Every Monday at 08:00 |
| **Monthly statements digest** | Financial reporting | The month's revenue and profit against the month before, the three lines that changed most, and what explains the profit | On day 3 of every month at 08:00 |
| **Forecast against actuals** | Financial planning | The latest complete month against the forecast, the five lines furthest from it, and the assumptions the month puts in doubt | On day 5 of every month at 08:00 |
| **Ledger hygiene check** | Accounting | Postings that break the usual pattern, what is unusual about each, and the accounts with the most of them | Every Monday at 08:00 |
| **Project cost watch** | Industry-specific | For a firm that keeps each project or contract as a cost centre: each one's cost against its budget, and those about to run over | Every Monday at 08:00 |
| **Collections and DSO watch** | Accounts receivable | What customers owe against the month before, days sales outstanding, what is older than 60 and 90 days, and the five largest customers | On day 3 of every month at 08:00 |
| **Payables close review** | Accounts payable | The month's closing payables, the largest supplier balances, unapplied payments, and possible duplicate payments to verify | On day 3 of every month at 08:00 |
| **Cash runway review** | Treasury | How long the cash lasts at the average of three months and at the last month's rate alone, and why the two differ | On day 3 of every month at 08:00 |

The five templates above are under accounts receivable, accounts payable, treasury, expense management and
month-end closing, so each of the catalog's ten categories has at least one entry.

- **Finding one.** Type in **Search the catalog**: an entry is shown when every word you typed is somewhere in its
  name, what it is for, what it does, its category, its publisher or the names of the abilities it lists. Choose a
  **Category**, or **Where it is from**. The page says how many of the entries are shown.
- **Reading one before you use it.** Each card says what the entry is for, who it says published it and in which
  version, the languages it is written in, when it runs, and every ability it names with what that ability does
  (reads, calculates, creates, changes or sends). **Read its words** opens its responsibilities and its rules.
- **Using one.** **Use** opens the builder with the five steps filled in, in your language where the entry has
  it. Nothing is saved and nothing is switched on. An editor can use an entry; a viewer can read the catalog.
- **What an entry may do is decided when you use it, here.** Only what reads this workspace's own data or
  calculates arrives ticked. Everything shipped with the Desk asks for nothing else.
- **Where an entry is from.** *Written with the Desk* means one of the five templates, each tried on the Desk's
  sample books. *A file of the catalog folder* means a file that was added to the Desk's own files; who it says
  published it is the file's own word.
- **Signed, or not.** Most entries say *Not signed*: nobody vouches for who wrote them. *Signed by* a publisher is
  said only when the file's signature was checked against a key that whoever runs your Desk set for that publisher.
  *Signed, with a key this Desk does not trust* means the file is signed and nobody here can say by whom.
  *Signature check failed* means the file was changed after it was signed, or was not signed by who it names: do
  not use it. A signature never gives an agent more to read or do.
- **Nothing is fetched.** The catalog is part of the Desk you installed. It works with no network, it is the same
  for every workspace of this Desk, and it changes when the Desk is updated. There is no catalog on the internet
  that the Desk reads, and no setting that adds one.

## Starting from something saved here

A workspace usually holds, already saved, the things somebody looks at again and again. **New agent** lists them
under **Start from something saved here**, between the sentence box and the templates, when there are any:

| What was saved | The agent it becomes |
|---|---|
| A **dashboard** with widgets | Reports the same figures on a timetable. One line of *What it is responsible for* for each widget says what the widget asks of its data: "Report “Spend by month”: the sum of “Debit” for each month of “Date”, from the dataset “General ledger”, only where “Account code” is one of “6100”, “6200”." |
| A **cost centre** that is not closed | What it has cost, its budget and when that runs out if it has a budget, its largest lines, and what was paid |
| A **forecast**, each scenario by itself | The latest month against the forecast, the lines furthest from it, and the lowest cash |
| The **KPIs** that have a target or a warning level | Each of them against its target, and the ones that are off it |
| The **month-end close** | The month-end close template (above) |
| A **workflow** that asks the assistant one question on a timetable | The same question, on the same timetable, told to the same people. Any other workflow stays a workflow and is not listed |

A dashboard's own page and a cost centre's own page have a button for the same thing, **Turn into an agent**.

Choosing one fills in the five steps, like a template. Then it is your agent:

- Nothing is saved and nothing is switched on. Read each step, change any word, and save. **Discard the draft**
  gives the empty form back. What you save is an agent that is not switched on.
- It ticks only abilities that read or calculate, and the page lists them first. A draft from a dashboard ticks
  *Total and group the figures of a dataset*, which can read any dataset you can read, not only the dashboard's:
  untick it if that is more than you want the agent to have.
- **A widget is said whole or not at all.** When a widget cannot be put into one sentence with nothing left out (a
  column or a dataset that is no longer there, a list of more than twelve values, more than one order, a sentence
  too long), it is left out and the page names it. Add what the agent should report for it yourself. The first ten
  widgets that can be said are; a dashboard with more has the rest named in the same way.
- **A workflow's timetable is carried only when the builder has the same one.** If it has none that says exactly
  the same times, or the workflow keeps a clock other than the workspace's, the draft has no timetable and the
  page says so. A question that is too long for an agent's rules, or that holds a placeholder such as
  `{{trigger.input}}`, is not carried, and you write what the agent does.
- A thing whose own name cannot be used in an agent's words (it holds a placeholder, or something that looks like
  a password or a key) is not turned into an agent, and the page says to rename it.

**This list is what was saved, and nothing else.** It is not worked out from what you open, click or type, or
from your habits: the Desk reads the saved things themselves, and not its audit log, your sessions or your
conversations. Opening the list and opening a draft write nothing down.

What the sentences of a draft from a dashboard ask for is yours to check, as with any agent: try it with **Test**
before you switch it on. The Desk does not compare what the agent reports with what the dashboard shows.

## Starting from a file

An agent can be taken out of a Desk as a file and brought into another one: your own second workspace, a
colleague's Desk, or a Desk in another firm. The file is small and can be read in any text editor. Its name ends
in `.agent.json`.

**Taking an agent out.** On the agent's page, **Take out as a file** saves the file to your computer. Any editor of
the workspace can do this for any agent they can read; a viewer cannot. The page then says what the file holds
and what it does not:

- It holds the agent's name, what it is for, its responsibilities, its rules, the names of the abilities it was
  given and of the built-in skills it follows, its timetable, and what it says about memory.
- It holds nothing of the workspace, of its people or of the agent's history: no version, no note, no run, no
  result, no approval.
- It leaves behind, and the page lists which of these your agent had: rules approved from one of your policies
  (each rests on a document that stays here); skills your workspace wrote or imported itself; the clock its
  timetable named; and who is told the result, where, and whether a person reads it first.

What you wrote into the agent's words goes with it. If its rules name a customer, the file names that customer:
read the words before you give the file to somebody outside. A team cannot be taken out; take out its agents.

**Bringing a file in.** **New agent** has **Start from a file**. Choose a file and the five steps are filled in,
like a template. Then it is your agent, and these hold whatever the file says:

- Nothing is saved and nothing is switched on. Read each step, change any word, and save. **Discard the draft**
  gives the empty form back. What you save is an agent that is not switched on, and it is yours.
- **What it may read and do is decided here, not by the file.** Only an ability that reads this workspace's own
  data or calculates arrives ticked. An ability that creates, changes, sends or reaches an outside account is
  never ticked for you: the page names it, and you tick it yourself in step 3 if you want it. An ability you
  cannot use here is named and left out, and so is a name this Desk has no ability for.
- **The result goes to you alone**, in the app, until you say otherwise in step 4. A file cannot say who is told.
- Its timetable, if it has one, is read on your workspace's clock. Check it in step 4.
- A skill the file names is kept only if it is switched on in your workspace.
- If the file's words held characters nobody can see, they are taken out and the page says how many there were.
  Treat that as a reason to read its rules slowly.

**A file's rules are somebody else's words.** The Desk checks what a file is, and does not judge what its rules
mean. Read them as you would a stranger's instructions to a new member of your team, try the agent with **Test**
before you switch it on, and tick nothing you do not understand.

A file that holds anything other than an agent's words and names is refused as a whole, and the page says so:
nothing of it is read. A file made by a newer Desk than yours is refused too, and says that.

## Creating an agent

The builder has five steps. You can move between them in any order from the list of steps,
and **Save draft** is available at every step once the agent has a name. Nothing runs until you switch the agent on.

| Step | What it asks | Needed before the agent can be switched on |
|---|---|---|
| 1. The job | A name, one sentence on what the agent is for, and its responsibilities, one on each line | A name, and either a responsibility here or a rule in step 2 |
| 2. How it works | Rules it follows, in your own words; the skills it reads each time it runs (at most 8); rules you approve from a policy document (at most 12, below); and whether its runs are told what the workspace remembers (below) | Nothing |
| 3. What it may read and do | The abilities it may use (at most 40), by group. A box finds one by the words of its title, and the list can be narrowed to what reads, calculates, reads from outside the Desk, creates, or changes or sends | At least one ability, and each one usable by you now |
| 4. When it runs and who hears | **When I start it** or **On a timetable**; who hears the result; through which channels; whether a person reads the result before it is delivered | Nothing |
| 5. Check and save | The whole agent in plain words, and what is still left to finish | |

Things worth knowing at each step:

- **Words.** What you write is kept as you wrote it, with characters that cannot be seen removed. `{{` is refused,
  and so is text that looks like a password, a card number or a bank identifier: an agent's definition never holds a
  secret.
- **Abilities.** An ability marked *waits for approval* stops for a person each time the agent uses it. An ability
  shown as *Nothing to work with yet* can be chosen (for example before the ledger is imported), and the agent stays
  a draft until it has something to work with. An ability you cannot use yourself (your role is too low, an admin
  switched it off for agents, or the workspace keeps its data inside the organization and the ability sends data
  out) cannot be chosen.
- **Timetable.** Every day, Monday to Friday, Sunday to Thursday, once a week, once a month, or another timetable
  written as a cron expression. The working week is named in full because it is not the same week everywhere. Times
  are in the workspace's time zone, and the page shows the next three times the timetable would start the agent.
  Under it you say what happens **if the Desk is off when a run is due**: *Start it once when the Desk is back*
  (what a timetable does unless you say otherwise) or *Leave it out and wait for the next time*. "An agent on a
  timetable" below says what each means.
- **Who hears the result.** Only you, admins and owners, editors and above, or everyone in the workspace. There is
  no field for an address: a result goes to members of the workspace and to nobody else.
- **Reading the result first.** When the result goes to anybody but you, a person reads it and approves it before it
  is delivered, unless you untick the box; the page then says that the result will go out unread. Rejecting a
  result delivers nothing.

**Save draft** keeps the agent as a draft. **Save and switch on** saves it and puts it to work at once; it is
offered only when nothing is left to finish.

### Rules from a policy

If the company has a written policy (expenses, procurement, collections, the month-end, who approves what), the
agent can be given rules from it. Add the policy under **Documents** first, as any document is added. Then, in
step 2 of the builder, under **Rules from a policy**, choose the document and press **Read it for rules**.

The Desk answers with the rules it found, one under the other. Each shows:

- **the rule**, as one sentence;
- **where it is from**: the policy, and the heading and the page it is under;
- **how it was read**: *taken word for word from the policy*, or *restated by the workspace's model*, and then the
  policy's own words are shown under the rule so that you can compare the two;
- **what is unclear**: words that leave the measure to the reader ("where possible", "promptly"), a limit with no
  figure, a pointer to another section or document, a figure the model put in that the policy's words do not hold;
- **what it may disagree with**: another rule of the list, or a rule the agent already has, that speaks of the same
  thing with a different figure;
- **what to confirm before you approve**: always its meaning; a figure with its currency or unit; and, where the
  policy's sentence is about approving, paying or posting, that those are what people do: an agent can check and
  report on them and does none of them.

Press **Approve as a rule** or **Leave out** for each. An approved rule moves into the form with where it is from,
and you can still change its words. **Nothing is a rule of the agent until you have approved it here and saved the
agent, and it works from the version you then switch on.** Reading a policy saves nothing.

Worth knowing:

- **The Desk follows nothing a document says.** A policy is read as text. If a sentence in it tells its reader to
  do something, or speaks of abilities, permissions or settings, the Desk shows it as a sentence and says so beside
  it. Approving it keeps the sentence; it gives the agent no ability and changes no setting.
- **Who reads the policy.** The workspace's model, if it has one: every rule it lists must rest on words the Desk
  finds in the document, in the section the model named, or the rule is dropped and counted. With no model, or in
  a workspace that keeps its data inside the organization, the policy is sent nowhere, and plain rules take every
  sentence that obliges, forbids, limits or asks for an approval, as it is written.
- **What is left out is counted.** A sentence too long to be a rule is left out whole, never cut. One that holds
  something that looks like a password, a card number or a bank identifier is not shown. A long document is read
  from its start (about 60,000 characters), and the page says when there was more.
- **The flags are a reader's aid.** They are found by lists of words and by comparing figures. A rule with no flag
  is not thereby clear, and the Desk does not know whether two rules can both hold: that is yours to decide.
- **A rule is a sentence the agent is told**, with the policy and the place it is from, after its own rules. The
  two share one size (3,000 characters as they are told to the agent), and the page says when a rule has no room.
  The Desk does not check an agent's result against its rules: try the agent with **Test** before you switch it
  on, and have its result read before it is delivered where it matters.
- The agent's page lists its rules from policies with where each is from. When the document is changed or removed
  later, the rules stay as you approved them.

If you leave the builder without saving, what you typed is still there when you come back to it in the same tab,
with a button to start again from what is saved. Nothing of an agent's words is written to the browser's storage.

### Memory

The workspace has a **Memory** page: short sentences its people saved for the assistant to reuse (a materiality
threshold, an account mapping, who approves what), each approved by a person. An agent's runs are told the ones
that bear on its task, as the assistant is told them in a conversation. In step 2 of the builder, under
**Memory**, you decide two things:

- **Tell its runs what the workspace remembers.** Ticked unless you say otherwise. Unticked, its runs are told
  nothing of the memory.
- **How old a memory may be.** *However old it is*, or saved or changed in the last 30, 90, 180 or 365 days. A
  memory nobody has saved or changed for longer is left out for this agent. It stays on the Memory page.

Worth knowing:

- **It is the workspace's memory, never a person's own.** A memory you saved as *Only me* is told to no agent,
  yours included: what an agent writes is read by other people.
- **Only what a person approved.** A memory that waits for approval, was discarded or was archived is not told.
- **An agent cannot save or change a memory.** When one looks wrong to it, it is asked to say so in its result;
  you correct it on the Memory page.
- **A memory gives an agent no permission.** It is told as a sentence to work by. What the agent may use, who
  hears its result and whether a person reads it first stay what you set, whatever a memory says; and where a
  memory disagrees with the agent's own rules, the agent is asked to follow its rules and say so.
- **A figure from a memory is named.** Under a result the Desk lists the figures it found in a memory and in
  nothing the agent read in that run, and says that a memory may be out of date. With memory switched off, such a
  figure is listed with the ones found in nothing.
- **A test is told no memory**, and changes none.
- The setting is part of the version: changing it is a new version, which works once you switch it on. A team has
  no such setting; each of its agents has its own.
- An agent is not told what its earlier runs said. If something from a run should be known next time, save it on
  the Memory page.

## An agent's page

- **Its state**: a draft (something is left to finish), ready (finished, not switched on), active, paused, or in the
  archive. Under it the page says whose the agent is.
- **To finish**: what stands between the agent and being switched on, when there is anything.
- **What this agent does**: the same plain-words description as the last step of the builder, with the next run of
  a timetable on the timetable's own clock.
- **Runs**: each run with how it started (by hand, on its timetable, or as a step of a team's plan), the version it
  ran and how it went. A time
  of the timetable that did not run is in the list too, marked *did not run*, and so is a try that is waiting for
  its time, marked *will try again*. Opening one shows its steps and what the agent produced, and for a run on
  its timetable the time it was for, whether it started late, and why it was passed over or ended when the Desk
  did that. A run that is under way is read again by itself, and has a button to stop it. Everybody in
  the workspace sees that a run happened and how it went; what it produced is shown to the agent's owner, to
  admins, and to the people the result was delivered to. Somebody it was delivered to sees the result as it was
  delivered and nothing else of the run. Under the result the Desk says how many figures it holds and whether
  each was found in what the agent read, and names the ones that come from saved memory. For the owner and for
  admins, **The details of this run** list the memories the run was told, as each read then. The conversation in
  which the agent did the work is a private
  conversation of its owner: **Open the conversation** is offered to the owner and to nobody else.
- **What it would be told from memory**: the memories a run would be told if it started now, each with who saved
  it, when it was last saved or changed, and whether it is always included or bears on the task; and how many are
  left out for their age or because they look like a secret. Each leads to the Memory page, where it is
  corrected, archived or deleted. Everybody in the workspace sees this list, and it holds nobody's personal
  memory. While a newer version waits to be switched on, it describes the version that is at work. A team has no
  such list.
- **How it has done**: shown to the owner and to admins (below).
- **Tests**: shown to the owner and to admins. Each test with what it was tried on and how it ended; opening one
  shows its report (below).
- **Versions**: every save, newest first, with who saved it, when, and the note they left.

What you can do there:

| Action | Who | What happens |
|---|---|---|
| **Switch on** | The owner | The newest version is checked against the workspace as it is now and put to work. The page asks first, saying when it will run and that it works as you |
| **Test** | The owner, unless the agent is in the archive | The newest version is tried once, switched on or not. Nothing is sent, created or changed |
| **Run now** | The owner, while the agent is on and no run of it is under way | A run starts at once, whatever the timetable says. While another run is under way the page says so instead |
| **Stop this run**, **Do not try again** | The owner or an admin | The run stops where it is: the assistant is cut off, and anything it was waiting to have approved can no longer be approved. A try that was waiting for its time is not made. When an admin stops a run, its owner is told who did |
| **Pause** | The owner or an admin | Nothing starts the agent any more, and a run that is under way stops at its next step |
| **Resume** | The owner | The version that was on is checked again and goes back to work |
| **Edit** | The owner | Opens the builder. Saving makes a new version |
| **Read** / **Restore** a version | Everybody reads; the owner restores | Restoring saves the earlier version again as the newest one. Nothing is lost |
| **Make a copy** | Anybody with the editor role | A new draft that is yours, with none of the original's history and nothing switched on |
| **Put in the archive** / **Take out of the archive** | The owner or an admin; the owner takes it out | In the archive an agent cannot run or be changed. It comes out as a draft |
| **Delete** | The owner or an admin | The agent and its versions are removed, and its tests with them. Its runs and what the audit log says about it are kept |

### How it has done

On an agent's page, for its owner and the workspace's admins. Choose **The last 7 days**, **The last 30 days** or
**The last 90 days**. Everything in it is counted from what the Desk kept of the agent's runs. No model is asked
how the agent did, and nothing is taken from what a model said of its own work.

| Part | What it says |
|---|---|
| **Runs** | How many started, and how many finished, failed, were stopped, were rejected by the person who read the result, or are under way. Under it: how many the Desk stopped because nobody decided in time, what started them (its timetable, a person, a team's plan), the times of its timetable that did not run, how many were tried again after a failure, and what the same number of days before looked like |
| **What people decided** | The results a person was asked to read before delivery, and how each ended: approved as written, approved after changes were asked, rejected, sent back and not read again, closed without a decision, or still waiting. The actions it proposed, the same way. How often a person asked for changes, and how long the decisions took |
| **How long a run took** | From its start to its end, the time it waited for a person included: half of the runs took this long or less, and the longest took this long |
| **Calls of abilities** | How many it asked for, how many failed, and how many were refused because what it asked for is not one of its abilities, with the names it asked for |
| **Figures in its results** | In how many results every figure was found in what was read or in saved memory, in how many a figure was found in nothing, and in how many a figure came from saved memory |
| **What it used** | The calls to the model and the tokens in and out, as the provider reported them, and under them what that cost |
| **What ended more than one run** | An error or a reason that ended two runs or more, with how many |
| **By version** | When more than one version ran in the period: the runs and the decided results of each |
| **Worth a look** | Sentences about what the counts show, when something happened at least twice |

Three things to know when you read it.

**What people decided is not accuracy.** Under the decisions the page says so: they are decisions people made,
nothing independent says what each result should have been, and a result that was approved as written can still
be wrong. The Desk shows no accuracy, no score and no percentage for an agent, here or anywhere else.

**The cost is worked out.** It is the tokens of the runs at the rate an admin entered for the model under
**Settings**, **Usage**, **Token rates**. The page writes it as *Worked out, not a bill*, by the currency of the
rate, and says how many runs it covers. Runs whose model had no rate are counted apart and are in no amount. With
no rate entered, no cost is shown: the page says that none is stated.

**Nothing under "Worth a look" changes the agent.** Each sentence is read from the counts by a fixed rule: results
sent back or rejected, the same error ending several runs, calls for something that is not one of its abilities,
results with a figure found in nothing, times of its timetable that did not run, runs ended because nobody decided
in time, decisions that took more than a day. None of them can be applied by pressing something, none tells you
to stop having the agent's results read, and none gives the agent anything. If you agree with one, change the
agent yourself: **Edit**, save, and switch the new version on.

For a team the page counts the team's own runs, and what they used is what the runs of their steps used. Each step
of the plan at which a person reads is counted as a reading of its own.

## An agent on a timetable

An agent on a timetable starts by itself. Nobody has to be signed in for that: it works as its owner because the
owner is written on the agent, and what that person may do is looked up again each time something is about to
happen.

- **A time runs once.** Each time of the timetable has one run, whatever else happens to the Desk at that moment.
- **One run at a time.** While a run is under way, **Run now** is refused. If the next time of the timetable comes
  while the last run is still working, that time is passed over and the list says *did not run*; you are told once,
  not every time. If the last run is only waiting for somebody's decision, it is ended, because nobody decided in
  time, and the new run starts: the reader finds the newer result under **Approvals**, not the stale one.
- **A time the Desk could not start on.** A Desk that was switched off, or a computer that was asleep, starts the
  run once when it is back. The run says the time it was for, when it really started, and how many later times had
  passed by then; those are not run. If you chose *Leave it out* in the builder, a run that would start five
  minutes late or more does not start, and the list says so.
- **Trying again.** When a run on its timetable fails because the model could not be reached, or because the Desk
  restarted in the middle of it, it is tried again after five minutes and, if that fails too, after thirty more. You
  are told it failed only when the third try has failed. It is not tried again when it had already done something
  a second try would do twice: when a person had approved one of its actions, or when it had created, changed or
  sent something. A run you start by hand is not tried again either; you are looking at it and you decide.
- **A day at most.** A run that has not finished a day after it started is ended and marked as failed. The usual
  cause is a decision nobody made.
- **When its owner can no longer act.** If the owner is removed from the workspace, made a viewer, or has their
  account disabled, the agent's runs stop and its timetable starts nothing: each time is marked *did not run*, and
  the workspace's admins are told once. Nothing is deleted. When the owner can act again the timetable goes on.
- **When what it reads is gone.** If the ledger an agent works on was removed, or a connection it reads was taken
  away, the agent does not run: the time is marked *did not run* with the reason, you are told once, and the
  agent's page lists under **To finish** what each ability is missing. **Run now** says the same. No model is asked
  to report on books that are not there. Import the data or connect the account again and the next time runs.
- **Whose clock.** A timetable with no time zone of its own follows the workspace: if an admin changes the
  workspace's time zone, the next run moves to the new clock at once. On the night a clock is put back and shows an
  hour twice, a time in that hour runs once; on the night it is put forward, a time it never shows runs when the
  clock jumps over it. "Today" in what the agent is asked is the workspace's day.

## Approvals

When an agent wants to deliver a result that a person reads first, or to send or change something, it asks and
waits. What it asks for is on the **Approvals** page.

**Who decides.** The agent's owner and the workspace's admins. Everybody else sees that something waits, which
agent asked and since when, and not what it says: an agent reads with its owner's rights, and its result has not
been delivered to anybody yet. The Inbox lists an agent's request too and leads here.

**What the card shows.**

- *What approving does*: delivers the result to the members named, sends an e-mail to addresses outside the Desk,
  sends a message to a member, changes a file, and so on.
- *Who it reaches*: each member with their role and how they are told, or each address of an e-mail.
- *What it says*: the whole result, or every part of the action.
- *What it was worked out from*: the day the agent was told it is, and the workspace's datasets with when each was
  last written.
- *What the agent did to get here*: the abilities it used, and whether every figure in the result was found in
  what they answered.
- Under a result that waits, in a warning: the figures the Desk did **not** find in anything the agent read, when
  there are any. You see them before you decide, without opening anything.
- *What happened to it*: who asked for changes, who commented, who decided, in order.
- When it stops waiting. A result waits a day; an action that leaves the Desk waits four hours.

**What you can do.**

| Action | What happens |
|---|---|
| **Approve** | The result is delivered, or the action is carried out, once. For something that leaves the Desk you may be asked for your password again |
| **Ask for changes** | Nothing is sent. The agent reads your words and does the work again, or proposes the action again, and what it produces waits for a decision again. Three times at most in a run |
| **Reject** | A result is not delivered and the run ends. An action is not carried out, and the agent goes on without it |
| **Add a comment** | A note for the others who decide. It decides nothing |

**When an approval no longer stands.** You approve what the card shows. If that stops being true while it waits,
the approval is closed, the run is ended and nothing is sent; the card and the run say which of these happened:

- the agent was changed: another version was switched on that does other work or is for other people (changing
  only its timetable does not count);
- the people it would reach are no longer the same: somebody joined or left the workspace, or changed role;
- the workspace's data changed: a dataset was imported again, added or removed, so what the agent prepared may no
  longer be right.

The card says so before you press anything, and the Desk closes it by itself within a few seconds. Run the agent
again to get a result on things as they are now.

**When nobody decides.** At the end of its time the approval is closed, the run is ended, and the owner is told.

**A figure the Desk did not find.** The Desk checks every figure in a result against what the agent read: what its
abilities answered, sums worked out again from those, and your own words in its task. The agent does not make this
check and cannot change what it finds. A figure found in none of these is named, wherever the result is read:

- on the card, before you decide;
- under the result on the run's panel, for everybody who is given the result;
- at the end of a message that leaves by e-mail or a chat app, in its reader's language.

An agent you set to deliver **without** a reading is given one all the same when its result holds such a figure
and goes to anybody but you: the result waits on the Approvals page, the card says why, and the run's account says
it too. You can approve it, ask the agent to take the figure out or show where it comes from, or reject it. A
result that goes to you alone is delivered to you with the figures named. The Desk does not judge whether the
figure is right, and it never changes the result: a figure it names may be correct and come from somewhere it does
not read. That is yours to decide.

**A message from an agent.** When an agent writes to a member of the workspace, with your approval, the notice
says so: "From *the agent's name*, an agent of *its owner*", and it leads to the agent's page.

## Activity

**Activity** lists what the workspace's agents did and what was done to them, newest first: each run and how it
went, each request for approval and how it stands, and each time an agent was created, changed, switched on,
paused, archived or deleted, with who did it. Every member can read it. It holds no words of a result or of a
request; a line leads to the run or to the approval, where you see what you may.

On a run's own panel, the agent's owner and admins also see **What happened**, one line to a moment: when it
started and how, each ability it used, what it asked for and who decided, when it delivered and to how many, how it
ended. **The details of this run** adds what it was given, each call with what it was for and how long it took,
the decisions with the words written on them, and what the model's calls came to. None of this is written by the
model: it is what the Desk recorded.

## Testing an agent

**Test** tries the newest version you saved, once, without doing anything for real. You do not have to switch the
agent on first, and testing does not switch it on. You choose what to try it on:

- **The sample company.** An invented company with fourteen months of books, which comes with the Desk. Your own
  data is not read, so this works on the first day.
- **This workspace's own data.** A copy of your datasets is made for the test and deleted when it ends. Choose the
  last 7, 30 or 90 days, or a first and a last day. The copy holds nothing dated after the last day, and the agent
  is told that the last day is today. Rows before the first day stay in the copy, because a balance on a day is
  made of everything before it; the first day tells the agent which period to look at.

What a test does with each thing the agent may do:

| The ability | In a test |
|---|---|
| Reads the ledger or a dataset, works a figure out from them, or reads the month-end close | Runs, over the copy |
| Prepares the month-end close | Runs, on the copy only. Nothing appears in your workspace |
| Sends or changes something (an e-mail, a message to a colleague, a file) | Does nothing. The report lists it under what would wait for approval |
| Creates something else (a dashboard, a workbook, a sync) | Does nothing. The report lists it under what a real run does at once |
| Reads documents, files, e-mail, contacts, cost centres, forecasts or a connected system | Is not read. The report says so |

The step in which a person reads the result first, and the delivery, are not part of a test: nobody is asked and
nobody is notified. What the assistant remembers is neither read nor changed.

The report says, in this order: what it was tried on, with the rows it could read in each dataset, how many of
them fall in the period, how many were left out as later and how many carry no date; what the agent produced, and
any figure in it that none of its abilities answered; what it called, in order; what would wait for approval and
what a real run does at once; what it did not try and why; how firm the figures are; what it used (calls to the
model, tokens, time, and the cost if a rate is entered for the model under Settings); and what the test cannot
tell you.

**How firm the figures are** has something to say in one case today. If the agent read a month-end close whose
bank statement writes its dates as numbers that all read both ways (04/11/2026) and nothing in the file says
which, the Desk read them day first. The report shows the bank reconciliation as it was read and as it would be
read month first, side by side. For a statement added before this version, it says the difference cannot be
worked out until the statement is added again.

What a test cannot tell you is written at the end of every report. The two that matter most: it is one run, and a
model may word its result differently the next time; and a copy of your data up to a past day is your data as it
stands today less the later rows, not your data as it stood on that day.

**What it will cost.** Above the list of tests, and again when you switch the agent on, the Desk says what the next
month would cost: the runs of its timetable in that month, each at what a run cost in the tests of the newest
version. It is an estimate, and it says how many tests it rests on, which model and which rate. If no rate is
entered for the model under Settings, it gives the tokens and no price. For an agent you start yourself it speaks of
one run. A real run may cost more than a test, so try the agent more than once, on your own data.

The newest twenty tests of an agent are kept. One test of an agent runs at a time. A test that is under way has a
**Stop the test** button, for the owner and for admins, and a test that has not finished after an hour is ended.

## A team of agents

A team does a job that takes several agents. For a month-end: one agent reconciles the bank, one reviews
expenses, one writes the closing note. You write the plan once. The Desk carries it out step by step and puts what
the agents produced into one report.

Three things hold for every team, whatever its plan says:

- **It is made of your own agents.** A step hands its agent words to work on, so a plan may name only agents that
  are yours and switched on. To use a colleague's agent, make a copy of it: the copy is yours and works as you.
- **A step can do what its agent can do, and no more.** A team has no abilities of its own. A step that sends or
  changes something waits for approval exactly as it does when that agent runs alone.
- **A step is handed what the steps it waits for produced, and nothing else**, marked as data. Nothing an agent
  writes decides where the plan goes next.

**Making one.** **New team** is on the Agents page. There are four steps:

1. **The team.** Its name, and what it is for in one sentence. A team does no work of its own.
2. **The plan.** The steps, in a list or as a flow ("The plan as a flow" below). **Add a step an agent does** and
   choose the agent, or **Add a reading by a person** where somebody should read what has been produced before
   the plan goes on; the other five kinds of step are under "What the Desk does by itself". For each step you say:
   - **Waits for**: the steps above it that must have ended first. A step that waits for nothing starts when the
     run starts. Steps that do not wait for each other work side by side, three at a time at most.
   - **When it runs**: whenever the steps it waits for have ended, or only on a condition about one of them: it
     finished, it did not finish, one of its calls failed or was refused, none did, or it wrote a figure that was
     not found in what it read. Of a step that read financial data you can also ask about **a figure it read**
     (below). The Desk answers this from what it recorded of that step.
   - **If it does not finish**: the plan stops there and nothing is delivered, or the plan goes on without it and
     the report says so.
   - **Try it again**: not at all, once more or twice more. For a step an agent does: only after a failure that
     may pass, such as a model that did not answer, and never when the step had already sent or changed something.
     For a step the Desk does by itself: after half a minute, and then after a minute.
   - **Heading in the report**: left empty, the step's result stands under its agent's name.

   Under the list is **What one run may use**: calls of abilities, tokens of the model and minutes, over every
   step together. A run that reaches one of them is stopped, and every step that is under way with it.
3. **When it runs and who hears.** As for an agent: by hand or on a timetable, who is told, and whether a person
   reads the report before it goes to others.
4. **Check and save.** The plan in plain words, and what is left to finish.

A plan has at most twelve steps, eight different agents and six steps in a row that each wait for the one before.
A team cannot be a step of a team.

**A run of a team.** The run's panel shows **The plan, step by step**: each step with how it stands, a link to the
step's own run, and why a step was not run or did not finish. The team's owner and admins also see what the run has
used of what the plan allows. A step whose agent is busy with a run of its own waits for it; and while a step has
an agent, that agent's own **Run now** is refused and a time of its own timetable is passed over.

**A reading in the plan** arrives under **Approvals** like any other request. You read what the steps before it
produced, with the calls each of them made. Approving lets the plan go on and delivers nothing. Rejecting ends the
run. Changes cannot be asked of a team's work, because it is the work of several agents: to have one agent do its
part differently, change that agent.

**The report** begins with how many steps finished and which did not. Then it has a section for each step, in the
order of the plan, as its agent wrote it. The Desk puts it together; no model rewrites it. A figure in any step
that was found in nothing that step read holds the whole report for a person before it reaches others.

**Stopping.** **Stop this run** on the team's run, or pausing the team, stops every step that is under way.
Pausing an agent whose step is working stops that step, and the plan then does what it says for a step that does
not finish. A step that is carrying out something a person approved at that moment finishes it and does nothing
after it.

A team has no **Test**: test each of its agents. An agent's page says which teams name it, because pausing,
changing or deleting the agent is felt by each of them.

### What the Desk does by itself

Not every step needs an agent. Five more kinds of step can stand in a plan, and none of them asks a model:

- **Add financial data.** The Desk reads one of seven things from your books by its own code, for the latest month
  of the ledger: what customers owe by age, what is owed to suppliers by age, the bank statement against the
  ledger, cash and how long it lasts, postings that break the usual pattern, the income statement of the latest
  month, or the KPI scorecard. What it reads is handed to the steps that wait for it, as data. A source whose
  books are not in the workspace yet says so, and the team cannot be switched on with it.
- **Add an ability.** The Desk uses one ability with nothing to fill in. Only abilities that read, calculate or
  make a record of the workspace are offered. One that sends or changes something with your approval is not: give
  that to an agent of the plan. An ability that makes or changes something needs a reading or an approval by a
  person before it, in every run; the form says so on the step until there is one.
- **Add an approval by a person.** The plan waits until the team's owner or an admin approves going on. The
  request shows the steps that wait for it and what the plan has produced so far. Rejecting ends the run.
- **Add a communication.** What the steps it waits for produced is prepared for people of the workspace: only you,
  admins and owners, editors and above, or everyone. You can write a few covering words. Nothing is sent until the
  team's owner or an admin has approved exactly what it says and whom it reaches; the request names each of them.
  If the people it would reach change before it is approved, it is closed and nothing is sent. You choose what
  happens when it is rejected: the plan stops, or goes on without it.
- **Add a notification.** People of the workspace are told a sentence you wrote, in the Desk. It carries nothing
  of any result, so it waits for nobody.

Nobody is named in a plan and no address is written: a communication and a notification reach members of the
workspace. To write to somebody outside, give an agent of the plan the ability to do it; that waits for approval
as it always did.

**A condition on a figure.** A step that waits for financial data can run only when one of its figures is more
than, at least, less than or at most a number you type: "What customers have owed for more than 30 days is more
than 5,000 SAR", "Months the cash lasts is less than 3", "The difference between the bank statement and the ledger
is more than 0". The figure is the number the Desk's own page shows (Receivables, the bank reconciliation, the
KPIs), compared to two decimal places. No word an agent wrote and no text in the books is part of the question. A
figure the books cannot give yet (a KPI with nothing to compute it from) cannot be asked about, and the step that
depends on it is then not run; the run says so. One step has one condition: there is no "and" and no "or".

The form refuses a plan that could not work before it is switched on, and says so on the step it is about: a
reading or a communication with nothing to read or send, a condition about a figure the step does not read, two
conditions on the way to a step that cannot both hold, a step that makes something with no person before it, and
a step that tells people something while a step it waits for may be passed over without a word about it.

**In the report**, what the Desk read has a section of its own only when no agent was handed it, no person read it
and no communication sent it. What was read for an agent appears as what the agent made of it.

### The plan as a flow

Above the plan are two buttons, **List** and **Flow**. They show the same plan: nothing is lost by going from one
to the other, and what you save is the same either way. Nobody has to open the flow, and its part of the app is
loaded only when somebody does.

The flow is drawn from top to bottom in the order a run goes: **Start**, then each step as a block, **The report**,
and **End**, which says who the report goes to. Steps that do not wait for each other stand in one row, under **At
the same time**. A block says what kind of step it is, what it waits for, its condition as a sentence, and
**waits for a person** where it does. A block with something left to finish says **to finish**, and opened, what.

- The round **+** between two rows adds a step there. It waits for the row above it.
- Clicking a block opens it: the same fields as in the list, and **Move up**, **Move down**, **Remove this step**.
- With the keyboard: Tab goes from block to block, Enter opens one, **Alt** with the up or down arrow moves it,
  and **Delete** takes it out. The keyboard stays on the block that moved.
- **Undo** and **Redo** work in both views (Ctrl or ⌘ with Z; with Shift, or Ctrl with Y, to redo). What you type
  into one step in one go is one change to take back.
- **What a run will do** tells the plan in order before anything runs: what happens at the same time, each
  condition, where a person is waited for, and where the report goes. Looking at it runs and sends nothing.
- **Version history**, for a team that was saved before, lists its versions. **Start from this one** puts that
  version's plan into the editor; nothing is saved until you save, and Undo takes it back.

On a phone the flow is one column and the menu of the **+** is a list.

### What you typed is kept

The builder keeps what you type with the Desk a moment after each change, for an agent and for a team. If you
close the window or lose the connection, the form opens again on what you had typed, on any device you sign in
from, and says **This is what you had typed and not saved**. It is kept for you alone: nobody else can read it,
an admin included. It is not a version, nothing runs from it, and it is thrown away when you save, cancel or
choose **Go back to what is saved**. If a newer version was saved in the meantime, the form says which version
you had started from. A text that looks like a password or a key is not kept, and the form says why.

## Stopping every agent, and a second person

**Rules** on the Agent Studio page opens what the workspace decides for all of its agents. Every member can read
it; an admin can change it.

- **Stop every agent.** An admin can stop every agent of the workspace at once, for example during an audit or
  while something is checked. A note can be left for the members. What waits for a person or for its time is ended,
  what the assistant is doing is cut, and nothing starts until the stop is lifted. The agents themselves stay as
  they are. When the stop is lifted, each agent runs again from its next time; nothing that was ended starts again.
  The owner of an agent whose runs were ended is told.
- **The server's stop.** The person who runs the server can stop every agent of every workspace. The page says
  so, and it is lifted on the server, not on the page.
- **A second person.** An admin can decide that the workspace asks for one. Then a version of an agent is switched
  on only after an admin who is not its owner has reviewed it (**I have reviewed version 1** on the agent's page),
  and what an agent asks approval for is approved by an admin who is not its owner. Its owner can still reject. It
  needs two admins in the workspace.
- **How long runs are kept.** For ever, unless an admin sets a number of days, at least 30. The page says how many runs are older
  than that now and asks once more before it is saved. From then on a run is deleted when that many days have passed
  since it ended, with its result, its conversations, its approvals and its comments, and it cannot be brought back. A
  run that waits for somebody is not deleted. To keep one, open it on the agent's page and choose **Keep this run**;
  the agent's owner and admins can. Files a run made and what was already delivered stay.

An agent's page also says **What it may do now**: whose role it works with, each of its abilities and whether it
can be used at this moment, who hears it and who decides what it asks. Its owner and admins see its **History**:
who created, changed, switched on, paused or reviewed it, and when.

## Changing an agent that is switched on

Saving a change never switches anything on by itself. While a newer version is saved and not switched on, the page
says so, goes on describing the version that is at work, and offers **Read version N** and **Switch on version N**.
A run that started before you switched a new version on finishes with the version it started with.

## What an agent cannot do

It cannot use an ability that is not in its list, act for anybody but its owner, send a result to an address,
remove an approval a tool needs, change what it may do, reach an account of another workspace, change a row of the
books you imported, or run while it is paused, in the archive or deleted. A figure it made up cannot reach other
people as if it had been checked, and it is not found the next time because an agent said it once. These are
enforced by the engine on every step and not by the screens; `05-permissions-and-governance.md` says where, and
`15-security-test-report.md` names the test for each.

An agent works as you, and still it does not read everything you can. Given **Search the workspace's saved memory,
files and datasets**, it searches what the workspace shares: not your conversations, not the conversations your
other agents worked in, and not a memory you saved as "Only me". Your own search, on the Search page and when you
ask the assistant yourself, is what it was.

## Limits today

- An agent is made from a sentence, from one of the catalog's thirteen entries (five of them the templates), from
  something saved in the workspace, from a file, or by hand. The catalog is what was shipped with the Desk: a
  workspace cannot add to it, nothing in it is signed, and the eight entries kept as files have not been tried on
  the sample books as the five templates have. A file carries one agent: a team has none, and a file does not carry who is told, a rule from
  a policy, a skill your workspace wrote or a clock. A file taken out of the Desk is not signed;
  its publisher can sign it outside the app (`07-agent-configuration-schema.md`), and the Desk then checks the
  signature when the file is brought in. What can be started from is a dashboard, a cost centre, a forecast, the KPIs with a target, the month-end
  close and a workflow that asks one question on a timetable; a saved file, a saved search or a conversation
  cannot. On a phone the **Turn into an agent** button is not on a dashboard's or a cost centre's page; the list
  under **New agent** is.
- The flow shows the steps in the rows they run in. It does not draw a line for every wait between two steps:
  each block says what it waits for in words. Steps are moved with buttons and the keyboard, not by dragging.
- A step the Desk does by itself reads the latest month of the ledger. A plan cannot name another month, give an
  ability something to work on, or compare one figure with another. A condition is one question.
- A communication and a notification reach members of the workspace, in the app and over the channels the team
  delivers by. A plan itself writes to nobody outside.
- The report is put together by the Desk at the end; a plan has no block of its own that makes a report in the
  middle. A reading or a communication shows what the steps it waits for produced.
- A team is made of its owner's agents only, and has no test of its own.
- A workspace whose datasets hold more than two million rows up to the last day cannot be copied for a test; the
  sample company can still be used.
- An agent whose runs keep failing is not paused by the Desk. Each time of its timetable is tried, and you are
  told each time one finally fails; pausing it is yours to do.
- The numbers above are the same for every agent and cannot be changed: a day for a run, an hour for a test, five
  minutes for "late", three tries.
- A run cannot be stopped in the moment it is delivering its result or carrying out something a person approved.
  The page says so; a moment later it can.
- A test's own messages (why it failed, for example) and the words of each action it lists are in English.
- How an agent has done is counted for the last 7, 30 or 90 days, from the newest 2,000 runs of the period (the
  page says when there were more), each time the page is opened. There is no such page for all the agents of a
  workspace together, nothing to download, and no accuracy: the Desk has nothing to measure one against. An
  error's own words under **What ended more than one run** are as the engine or the provider wrote them, in
  English.
- A policy is read from a document's text as the Desk extracted it when the document was added. It is not read
  again from the file, and a table or a scan that was extracted badly is read badly. The plain rules know lists of
  words in English, Arabic, Spanish and French; a rule written another way is not proposed, and you can type it
  under **Rules it follows** yourself.
- An agent's memory is the workspace's. No memory belongs to one agent, an agent is not told what its earlier
  runs said, and no memory is deleted because of its age: the setting only leaves old ones out for that agent.
  Which memories bear on a task is found from its words; you cannot choose them one by one.
- A template is part of the Desk. There is no catalog to add templates from and no file to import one from yet.
- The engine's own messages (for example why a field was refused) are in English in every language of the
  interface. What the Studio's own pages say is in English, Arabic, Spanish and French.
- Every member of the workspace can read an agent's own words (its responsibilities and rules).
- The runs of an agent that has been deleted are kept as a record and are not shown anywhere in the interface.
