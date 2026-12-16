# MathArchive

## About This Project

This question bank was written almost entirely by AI. Even so, getting it from the original idea to something barely presentable took me nearly a month, nearly a thousand yuan, and countless nights that should have been spent sleeping.

The real prototype of this question bank comes from the math question bank of Kaoji Middle School. I never obtained the source code of the original bank; instead, I crawled the question images and related data, then combined them with the large amount of study material I kept from my own high school years, gradually organizing and rebuilding a standalone math question bank system.

Because the sources vary, questions in this bank exist mainly in three forms: images, PDF crops, and TeX. Online editing of questions is not supported yet; updates are brought into the database through manual import, incremental sync, and similar means.

This repository keeps the complete architecture and main features of the bank, including question search, the tag dictionary, the source index, teaching objectives, lecture management, historical versions, study records, statistical research, PDF paper assembly, standalone HTML generation, and the corresponding maintenance system. To protect the teachers' work and the students' privacy, the real materials from the original bank are not published with this repository — only a few original example questions and fictional demo data are included for people to try.

## Why Build This?

Honestly, I find it hard to explain why, so long after the gaokao is over, I am still willing to spend so much time and money organizing a math question bank that I may no longer need.

It obviously brings me no economic return, and probably not many people actually need it. From a utilitarian point of view, spending this time on university courses would probably be far more meaningful.

But I simply enjoy doing it.

In an age where attention is constantly being sliced apart, finding something that genuinely interests me — something I can throw myself into so completely that I forget time passing — is already quite rare for me.

I will repeatedly verify the database over a few missing questions, spend hours on a single math formula rendering bug, and tweak fonts, sizes, line spacing, headers, and even the position of a horizontal rule over and over so that the generated handouts get as close as possible to the ones in my memory. Sometimes even I find my perfectionism a bit baffling — it is clearly good enough, yet I still cannot help wanting to improve it a little more.

Perhaps because what I want to preserve is not just tens of thousands of math problems.

The handouts, homework, and exams of my three high school years; those all-too-familiar layouts; the problems I once got right or wrong; even the traces of edits left on problems across different years — they are all proof that a life once really existed.

I hope that many years from now, even if I have forgotten most of my high school math, I can still open this bank, casually pick a few problems, and generate a handout that feels familiar.

I don't want them to disappear silently with graduation, broken devices, the shutdown of a website, or the passage of time.

Since today's technology allows me to preserve these things — then why not?

## About AI

This project is also a first-hand experience of the current state of AI development for me.

It is hard to imagine that an ordinary college student without mature software development skills could, with their own ideas and the help of AI, gradually build up a relatively complete system like this.

From database design to math formula rendering; from data consistency verification to statistical modeling; from a barely usable web page at the beginning to a question bank that now has search, paper assembly, research, and maintenance capabilities. A few years ago, all of this would have been almost unthinkable for me.

Of course, AI did not make all of this effortless. They make mistakes, miss data, act clever, and will tell you with a straight face that a problem has been solved when it actually has not. Sometimes two AIs audit each other for half a day, and in the end I still have to spot the problem myself.

I don't want to exaggerate my technical ability just because this project was written by AI; but neither do I think that realizing one's own ideas with the help of AI is something to be ashamed of.

The code can be written by AI, but what to build, why to build it, and what counts as good enough — in the end, those are still decided by a human.

At least for me, watching an idea that once existed only in my head gradually become something real, usable, and able to be preserved for a long time — the process itself is already interesting enough.

## About Current Shortcomings

Part of the UI in this repository may feel chaotic, and the design styles across different pages are not necessarily unified.

Apart from the fact that I really lack professional UI design ability, there is also a more down-to-earth reason: my Codex weekly quota is completely used up, and for now there is no smart enough model to keep tinkering, so it will have to make do for a while.

Besides, as a project driven by personal needs and developed with AI assistance, its code quality, generality, compatibility, and maintainability inevitably have shortcomings. There is still a long way to go before it becomes truly mature software.

This repository will keep being updated. As the private question bank keeps improving, I will do my best to sync the features that have general value into this public version.

## Finally

Thank you to the teachers who wrote, organized, and maintained the math materials for us during my three years of high school. Without their accumulated day-to-day work, this project would never have been born.

All I have done is to use the new technology of this era to find a more complete and longer-lasting way to preserve those materials.

This repository is a math question bank system, a memento I leave for my high school years, and a small proof that in the era of rapidly advancing AI, I once personally took part in and created something.

I hope it can be preserved forever.

And I hope that the me of many years from now will still have the same passion as now — willing to invest in something wholeheartedly, simply because I like it.

---

## Usage

**Environment**: Windows x64; Python 3.11+; optional TeX Live (pdflatex, used for formula typesetting in PDFs; the demo mode can skip it).

**Start**:

```bat
py -3 -X utf8 app\launcher.py start
```

Then open `http://127.0.0.1:<port>` in a browser (see `app\runtime\service.json` for the port). Fully offline-capable; `app\maintenance.py` provides data health checks, backup, restore, and safe release operations.

**Offline pages**: the HTML files under `独立网页\` work by double-clicking in a browser, with no service process required.

**Demo data**: contains only a few original example questions and fictional students/lectures/tags; no real school data. Questions are added and updated through data import and incremental sync.

**License**: to be published here after final confirmation by the owner; see `THIRD_PARTY_LICENSES.md` for third-party dependencies.
