# AI Engineer: Take-Home Assessment

**Better Direct · Reading government solicitations**

> The documents in this assessment are real, public solicitations from SAM.gov, exactly as the government published them. The quotes from "the team" are illustrative.

---

## How this works

One project. **You have 5 days. We expect about 12–14 hours of work.** Please don't spend more than 14. If you run out of time, send what you have and tell us what you cut.

Use any AI coding tools you like. We expect you to.

After you submit there is a 90-minute video call. You run your system on your own setup. We give it things you haven't seen. We ask you to change it while we watch. We point at parts of it and ask you to explain them.

**We are hiring the person, not the repository. Something in your submission that you can't explain or change will count against you more than something you left out.**

---

## The company

Better Direct resells IT products and services (laptops, servers, networking gear, software licenses, support contracts) to US government agencies.

Agencies publish what they want to buy as a **solicitation**. A solicitation is rarely one document. It's a package: a main document, a statement of what's needed, a price sheet to fill in, forms, and often later **amendments** that change some of it. The files arrive as PDFs, Word documents and spreadsheets, written by different people at different times. Some are scans. They don't always agree with each other.

A sales rep has to read the whole package, work out exactly what is being asked for, and decide whether and how to answer, usually within days. If the package is unclear or contradicts itself, the rep can send questions to the government's **contracting officer**, but only before a questions deadline.

We receive hundreds of these a week. Reading them is where the time goes, and misreading them is where the mistakes come from.

### Words you'll see

| Term | Meaning |
|---|---|
| Solicitation | An agency's published request to buy something. Also called an RFQ (request for quote) or RFP (request for proposal). |
| Notice | The solicitation's page on SAM.gov, the government's public contracting site. Each has a notice ID. |
| Attachment | One file in the solicitation package. |
| Amendment | A later change to the solicitation. It may change quantities, dates or requirements, or answer vendors' questions. The latest amendment wins. |
| Contracting officer | The government employee running the purchase. Questions go to them. |
| Statement of work (SOW) | The description of what's needed. Also appears as a statement of requirements, a performance work statement (PWS), or "salient characteristics". |
| Line item (CLIN) | One thing being bought: a product or service, with a quantity and a unit. |
| Brand name / brand name or equal | "Brand name" means only that exact product is acceptable. "Or equal" means another product is acceptable if it meets the listed characteristics. |
| Salient characteristics | The features an "or equal" product must have. |
| Set-aside | A restriction on who may bid, for example small businesses only. |
| NAICS code | A six-digit code for the type of business the purchase falls under. |
| Response deadline | When the quote is due. Always has a date, a time and a time zone. |
| Period of performance | For services and subscriptions, the dates the work covers. |

---

## The problem

We want a system that reads a solicitation package for a rep, so the rep starts from what the package says instead of from a blank page.

For one solicitation, it prepares a **quote-readiness package**: the facts of the purchase (the fields in `examples/intake-schema.json`), anything in the package that disagrees with itself or leaves out something a rep needs, and draft questions the rep could send the contracting officer. A rep should be able to read it as a PDF in ten minutes.

It also answers questions about the solicitations, one at a time or across all of them. `examples/questions.json` shows the kind of thing we ask.

## What we heard from the team

**A sales rep**

> "When a new solicitation lands I open every attachment. I'm looking for the same things each time: what they want, how many, by when, where it ships, whether it's brand-name only, whether we're even allowed to bid, and what I have to send back. It's in a different place every time. Sometimes it's in the PDF, sometimes it's only in the spreadsheet."

> "The thing that burns me is when two attachments disagree. The statement of work says 40 units and the price sheet says 45. Or the notice says quotes are due Friday and the PDF says Thursday. If I don't catch it and ask before the questions deadline, I'm guessing."

> "Half of what I ask the contracting officer is the same kind of question. I'd take a draft I can fix over a blank page."

> "If a tool tells me the due date, I need to see where it got it. I'm not putting my name on a quote because a computer said so."

**A sales manager**

> "I'd like to be able to ask things across everything we've received. Which of these need a site visit? Which are small-business only? What's due this week?"

> "When it doesn't know, it has to say it doesn't know. A wrong answer that sounds right costs us more than no answer."

**The engineering lead**

> "We run our own models on our own hardware, and there is never as much of it as we'd like. Whatever gets built has to work on a model we can host, and I need to be able to change the model without rewriting the system."

> "Anyone can make it work with unlimited GPU. I'd like to know what you do when the model you wanted doesn't fit."

> "I don't trust a demo. Tell me how I'd find out it had got worse after someone changed a prompt."

> "These documents come from outside, and our reps act on what the system tells them about them."

---

## What you get

- `data/`: 8 solicitations, one folder each. Each has its `attachments/` (33 files in all, exactly as published) and a `notice.json`, the public SAM.gov notice record. `data/README.md` lists them with their links.
- `examples/questions.json`: ten sample questions with answers we'd accept.
- `examples/intake-schema.json`: the fields of the intake sheet.
- `FAQ.md`.

There is no starter code and no model setup. You'll need git.

## The rules

1. **You run the models.** Open-weight models that you serve yourself: the language model, the embedding model, anything that reads scanned pages. No service where a provider runs the model and you send it text. Which models, how they are served and on what hardware is yours to work out; we don't recommend a setup. Use the hardware you have. We don't expect you to spend money.
2. **The model is configuration.** Every model your system uses is reached through an address, a key and a model name that live in configuration. Changing the language model means changing those values, not code.
3. **The model decides what to do.** You build the tools. The model chooses which to call and in what order, based on what it finds. A fixed script that runs the same steps for every solicitation is not what we're asking for. Where you constrain the model because it is unreliable, say where and why.
4. **We can run it.** From a fresh clone, your README takes us from nothing to results: setup, how to get and serve the models, and a command for each of these: parse the files in `data/`, ask a question, and produce the quote-readiness package PDF for one solicitation.
5. **Show your working.** Use git from the first hour and commit as you go; we read the history. Keep your conversations with your AI tools, exported or copied unedited, in `ai-sessions/`. We read them to see how you work, not to mark you down for using them.

Everything else is your decision. We have not listed what a system like this needs before a rep can rely on it without checking every line. Working that out is part of the job.

## What to send

Within 5 days, email us a link to a **private** GitHub repository with **bd-bkinge** invited as a collaborator. It contains:

1. Your system, and a `README.md` that gets us running.
2. What your system produced for each of the eight solicitations, exactly as it produced it.
3. `NOTES.md`, two pages at most, **in your own words, not your assistant's**: what we should know before a rep relies on this, what you cut, what hardware you had and what you ran on it, and roughly where your hours went.

## How we'll look at it

- Is what the system tells a rep true, and can the rep see where each thing came from?
- Would a rep act on what it produces?
- Do you know what it takes to run, and what you gave up to make it fit?
- What did you build that we didn't ask for, what did you leave out, and can you say why?
- On the call: can you explain it, change it, and tell us where it breaks?

We are not counting features, and we are not scoring how the PDF looks.

## Questions

Email **bhushan.kinge@betterdirect.com**. We reply within one business day. Don't wait on us: if something is unclear, decide, write the decision down in `NOTES.md`, and keep going.
