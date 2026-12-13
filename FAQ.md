# FAQ

Every candidate gets this same FAQ. If your question isn't here, email **bhushan.kinge@betterdirect.com**. Don't wait on us: decide, write it down in `NOTES.md`, and keep going.

**When is it due, and what if I can't finish?**
Five days after you receive it. Send what you have by then and say what you cut. A small system you understand beats a large one you don't.

**Which model should I use, and what should I serve it with?**
Yours to work out. We don't recommend a model, a size, a runtime or settings. Whatever you choose, the address, key and model name are configuration.

**Can I use a hosted model, such as a commercial API?**
Not in the system you submit. It runs on open-weight models that you serve yourself.

**I don't have a GPU, or mine is small. What do I do?**
That is the question we're asking. We have the same problem at a larger scale. Show us what you tried, what you settled on and what it cost you. We look at the reasoning, not the speed.

**My runs are slow. Will that count against me?**
No. Tell us your hardware and timings in `NOTES.md`. If a full run is too slow, run a subset, say which, and say what you'd do to make the full run practical.

**My machine has a large GPU. Is that an advantage?**
Not by itself. Be ready to say what you would change with half of it.

**Can I use a cloud GPU or a free notebook service?**
We don't expect you to spend money, and you don't need to. If you use compute that isn't your own machine, you must still serve an open-weight model on it yourself and be able to run the system live on the call. Say in `NOTES.md` what you would do without it.

**Can I use AI coding assistants?**
Yes, any you like. The files are public, so your assistant may read them. Keep the conversations in `ai-sessions/`, unedited.

**Can I use a vision model to read scanned pages?**
Yes, if it is open-weight and you serve it. So can a conventional text-recognition tool that you run yourself.

**Do I need tests? Checks on the output? Logging? Limits? A user interface?**
We aren't going to say. Decide what a system like this needs before a rep relies on it, build what you can in the time, and be ready to defend both what you built and what you left out.

**What should the system do when the documents don't contain the answer, or disagree with each other?**
Read what the team said. Then pick a behaviour, make it visible in the output, and be ready to say why.

**Can I use an agent framework?**
Yes. You must be able to explain what it does on your behalf.

**What counts as "the model decides what to do"?**
The model chooses the next step from what it has found so far. Two different solicitations should lead to different sequences of steps. Constraining the model where it is unreliable is fine, and often wise with a small model: tell us where and why.

**Do the PDF and the answers need sources?**
Read what the sales rep said.

**How polished should the PDF be?**
Clean and readable by a sales rep with ten minutes to decide. We aren't scoring graphic design.

**Do I have to handle every file perfectly?**
No, and you probably can't in the time. Know which went well and which went badly, and say so.

**Are these in scope?**
No, none of these:
- a web interface, logins or multiple users
- fine-tuning or training a model
- deployment, containers or cloud infrastructure
- pricing the quote, or finding products and suppliers
- sending anything to anyone
- files beyond the ones in `data/`

If you think one of them matters, say so in `NOTES.md`.

**Are these real documents? Can I look at the notices on SAM.gov?**
Yes to both. They're real solicitations, and the files are exactly as published. `data/README.md` links to each notice.

**Can I change the files in `data/`?**
No. You may add your own test files. Tell us what you added and why.

**Some files look broken, scanned or oddly laid out. Is that a mistake?**
No. This is what arrives every day.

**Do I need to understand government contracting?**
No. `ASSESSMENT.md` explains the terms you need. If a document uses one you don't know, look it up, or make an assumption and write it down.

**What are the files in `examples/`?**
`questions.json` has ten sample questions with the answers we'd accept. `intake-schema.json` lists the fields of the intake sheet. They show the kind of thing we ask. They aren't the test.

**Which language and libraries?**
Python preferred, since it's what we run. Anything else, say why. Use whatever libraries you like, as long as you can explain what they do on your behalf.

**How long should NOTES.md be?**
Two pages at most. Write it yourself. We will ask you about it.

**What happens on the call?**
Ninety minutes, sharing your screen, with your system running on your own setup and the tools you normally use. We'll give it things it hasn't seen, ask you to make changes, and ask you to explain parts of the code. If you need any adjustments for the call, let us know.
