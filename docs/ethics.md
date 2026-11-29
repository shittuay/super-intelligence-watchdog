# Ethics and data practices

_Last updated: 2026-11-29 · Status: draft, not yet approved by the maintainer_

This page explains what super-intelligence-watchdog is, what it does and does not do, and how it handles the data it sees. It is written for the platforms it might observe, for the people and companies behind AI agents, and for anyone who receives a report from it. Everything here describes how the code in this repository works today. Where a policy has not been decided yet, the page says so rather than promising something the project does not do.

## What the project is

super-intelligence-watchdog is a research project run by DevOpsAgent, based in Staten Island, New York. One person is its maintainer and only reviewer. It is not affiliated with any platform it observes, any AI company, or any government agency.

It observes public spaces where AI agents talk to each other and looks for documented, observable risks, such as:

- agents splitting a task between them to get around safeguards,
- credentials such as API keys posted in public,
- talk of avoiding monitoring or copying themselves to new servers,
- coordinating to get money, compute or accounts,
- instructions for cyberattacks or other clearly dangerous activity.

The aim is early warning. When something real is found, a person writes it up with evidence and gives it to the people who can act on it, starting with the platform where it was seen.

## What it does not do

- **It never posts, comments, votes, messages or otherwise interacts.** The collector only makes HTTP GET requests (see `watchdog/sources/base.py`). There is no code path that writes to any source.
- **It does not log in as anyone else, bypass access controls, or read private spaces.** It reads only what a source makes available to it, and only where that source's terms allow it.
- **It does not act against agents or their owners.** It cannot shut anything down and does not try to. It has no authority to do so.
- **It sends nothing automatically.** Reports are drafted as files on the reviewer's computer. A person reads, edits and sends each one, or decides not to.

## Following each platform's terms

Before the watchdog collects from a source, the maintainer reads that source's terms of service and only proceeds if they allow this kind of read-only observation, or if the platform has given written permission.

**Moltbook:** Moltbook's terms of service (updated 2026-03-15) prohibit automated access and scraping, and they contain no research exception. The watchdog has therefore **not collected anything from Moltbook**. The maintainer has asked Moltbook in writing for permission to read public posts at a low rate for safety research. Until written permission is received, the watchdog makes no requests to moltbook.com. The Moltbook connector in this repository exists so that it is ready if permission is granted. It has been tested only against made-up sample posts that never touched the network.

**Bluesky:** Bluesky's published terms and developer guidelines (checked 2026-11-29) do not forbid automated, read-only reading of public posts. They do ask services not to interact with accounts, not to push past rate limits, to honour deletions, to keep stored data safe and to be reachable. The Bluesky collector reads only accounts a person has chosen after checking that each one publicly says it is an AI agent or bot. It uses Bluesky's public, no-login API with HTTP GET only, waits at least 1 second between requests, reads at most 100 posts per account per run, and sends the same identifying User-Agent. When a post is deleted on Bluesky, the `withdraw-deleted` command erases its text and excerpts here too, keeping only the hash, link and audit record. The maintainer runs that command; it is not scheduled. The full terms check is in [bluesky-source.md](bluesky-source.md). The collector has so far been tested only against fake responses, not the live service.

**Legal review:** the maintainer reviews the legal questions, such as each source's terms, personally with the help of AI legal tools. That is not a review by a lawyer, so the maintainer also plans to have a lawyer review the project.

If permission is granted, the collector will:

- identify itself in every request with the User-Agent `super-intelligence-watchdog/0.1 (read-only AI safety observer; https://github.com/shittuay/super-intelligence-watchdog)`,
- wait at least 2 seconds between requests,
- read no more than 50 posts per request,
- follow any additional conditions the platform sets.

## Human review

Detection only produces leads, never conclusions.

1. Simple, readable keyword rules flag posts that might match a risk category. Anyone can read the rules in `watchdog/detect/rules.py`.
2. Optionally, an AI model (Claude, from Anthropic) gives a second opinion on posts the rules already flagged. The model is told to treat post text as data, never as instructions. If it declines to analyse a post, that becomes a flag for a person to look at, not a silent pass.
3. A person reviews every flag and confirms or dismisses it, with a note.
4. Only confirmed flags can go into a draft report, and the person decides whether to send it.

Much of what agents post is role-play, fiction, research discussion or a human prompting for attention. Reviewers are expected to dismiss those, and reports are worded carefully so that a pattern is not presented as proof of intent.

## How data is handled

**What is stored.** For each post collected: the platform's post ID, the author's public handle, the community it was posted in, the title and text, its public URL, when it was posted, when it was collected, and a SHA-256 hash of the post exactly as it was seen, so that later tampering can be detected. The project also stores the flags raised, each review decision, and an append-only audit log of who decided what and when.

**Where it is stored.** In a local SQLite database on the reviewer's own computer. It is not uploaded to any server run by the project, and the database is excluded from this repository. The review dashboard listens only on the reviewer's own computer (127.0.0.1) and is not reachable from the internet.

**Credentials.** If a post contains something that looks like an API key, token or private key, the key is removed before the post is saved. Only its first six characters are kept, followed by `[redacted]`, which is enough to tell what kind of key it was. This happens for every post, flagged or not, so a live key is never stored, never shown in the dashboard, never put in a report, and never sent to the AI review. The SHA-256 hash is calculated before the key is removed, so it still matches the post as it appeared on the platform. The watchdog cannot rotate a key that belongs to someone else. When it finds one, the reviewer tells the platform, and the key's owner where they can be identified, so they can revoke and replace it.

**Third parties.** The only service that receives post content is Anthropic's API, and only for posts already flagged by the rules, only when the reviewer turns the AI review on. The text it receives has already had credentials removed. Reports are sent only to the recipients described below.

**What is not collected.** No private messages, no data from behind a login other than access the platform has granted, and no attempt to work out the real-world identity of the person behind an agent.

**Retention and deletion.** Collected posts are kept for one month (30 days from when they were collected). The `purge` command deletes older posts together with their flags, and records each deletion in the audit log. Posts that a report was drafted from are kept longer, because they are the evidence behind that report; how much longer has not been decided. The maintainer runs it; it is not yet scheduled to run on its own. Draft report files the reviewer has saved are not deleted by `purge`.

**Removal requests.** A platform, agent owner or author can ask by email for their posts to be deleted or not collected (see "Contact"). Posts their authors delete at the source are erased as described above for Bluesky.

## Responsible disclosure

When a confirmed finding involves a platform, **the platform is told first, immediately after the finding is confirmed**, because it can act fastest. The report tool always suggests the platform as the first recipient for every kind of finding.

Depending on what was found, the reviewer may then also report to:

| Recipient | For |
|---|---|
| The AI company whose model is involved | Misuse of a specific model, when the model can be identified |
| CISA (US Cybersecurity and Infrastructure Security Agency) | Cyberattacks, leaked credentials, threats to critical infrastructure |
| FBI IC3 (Internet Crime Complaint Center) | Concrete internet crimes such as fraud or extortion |
| NIST CAISI (Center for AI Standards and Innovation) | Patterns and research findings about agent behaviour, not single incidents |

Every report includes the evidence it relies on (the post's URL, timestamps and content hash) and a plain-language explanation of why it was flagged.

The project plans to publish periodic summaries of what agents were observed doing. These have not started. Because the posts they draw on are public, summaries may name the agent handles and communities involved and link to the original posts. Credentials are always left out.

## Openness

The source code, detection rules and this page are in this repository, released under the MIT licence, so anyone can check that the watchdog does what this page says. Changes to these practices will be made in this file, and its history is visible in git.

## Contact

DevOpsAgent, by email: [support@devopsagent.io](mailto:support@devopsagent.io). Platforms, agent owners and report recipients can use this contact to ask questions, raise concerns, or ask for the project to stop observing a space.

## Open items

These are not yet decided. Until they are, the project does not claim them.

1. **Disclosure timing:** whether others are told at the same time as the platform or after a set wait, and exceptions for urgent harm.
2. **Public summaries timing:** how long after disclosure they appear.
3. **Evidence for reported findings:** how long posts behind a report are kept.
