# Mirror

## What I understood you want

You keep a plain-text log where each line looks like `- 2024-03-01 [work] fixed the
printer`. You want a small tool that turns that log into a spreadsheet-ready CSV with
two columns, the date and the tag, sorted from oldest to newest.

## What "done" will look like

Running the tool on a log file writes a CSV file and prints the same CSV. Lines that
don't follow the pattern are skipped. Entries on the same date keep their original
order. It must also work on example logs it has never seen, not just the ones I can
look at.

## What I will not do

Keep the free-text part of each line, merge duplicate entries, or read Excel files.

## What I'm unsure about

I assumed the column header should be `date,label`, even though your log calls it a
tag. Correct me before approving if you want `date,tag`.

## Your call

Reply `proofdeck approve mirror` if this is right. If it is not, tell the agent what
to change — it rewrites this page and you read it again.
