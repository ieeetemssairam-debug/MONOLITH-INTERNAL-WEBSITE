# Sending the passes with Grok

1. Open `/admin`, enter the admin key, press **Download mail sheet**.
2. Give Grok the sheet and the instruction below.
3. Ask for one test mail to yourself first. Open it on a phone and scan the QR.

The sheet holds everyone's pass links. Anyone with a link can use that pass, so share it only with the sender.

## Instruction for Grok

Attach the mail sheet, `mail_template.txt` and the QR images from **Download all QR images**, then say:

> Send one separate plain-text mail per row of the sheet, to the address in `email`. Never put
> two participants in one mail. Subject: MONOLITH: your {days} pass, participation confirmed.
> Use mail_template.txt as the body and replace {ticket_type}, {name}, {email}, {phone} and
> {college} with that row's values. In the body, keep only the "Day" lines that appear in the
> row's `days` column. Attach the image files named in `day1_qr_file` and `day2_qr_file`
> (skip an empty one). Never attach another row's file.
> First send one test to me only and wait for my approval. If you cannot attach the right file
> to each mail, tell me instead of sending.
