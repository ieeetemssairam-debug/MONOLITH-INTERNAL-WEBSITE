# Sending the passes with Grok

1. Open `/admin`, enter the admin key, press **Download mail sheet**.
2. Give Grok the sheet and the instruction below.
3. Ask for one test mail to yourself first. Open it on a phone and scan the QR.

The sheet holds everyone's pass links. Anyone with a link can use that pass, so share it only with the sender.

## Instruction for Grok

Attach the mail sheet, `mail_template.html` and the QR images from **Download all QR images**, then say:

> Send one separate **HTML** mail per row of the sheet, to the address in `email`. Never put
> two participants in one mail. Subject: MONOLITH: your {days} pass, participation confirmed.
> Use mail_template.html as the HTML body, keeping its formatting exactly. Do not convert it
> to plain text. Replace {ticket_type}, {name}, {email}, {phone} and {college} with that row's
> values. If the row has no Day 1 pass, delete everything from "DAY 1 START" to "DAY 1 END";
> do the same for Day 2. Attach the image files named in `day1_qr_file` and `day2_qr_file`
> (skip an empty one). Never attach another row's file.
> First send one test to me only and wait for my approval. If you cannot send HTML, or cannot
> attach the right file to each mail, tell me instead of sending.
