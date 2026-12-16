# Sending the passes with Grok

1. Open `/admin`, enter the admin key, press **Download mail sheet**.
2. Give Grok the sheet and the instruction below.
3. Ask for one test mail to yourself first. Open it on a phone and scan the QR.

The sheet holds everyone's pass links. Anyone with a link can use that pass, so share it only with the sender.

## Instruction for Grok

Attach the mail sheet and `mail_template.html`, then say:

> Send one separate HTML mail per row of the sheet, to the address in `email`. Never put two
> participants in one mail. Subject: MONOLITH: your {days} pass, participation confirmed.
> Use mail_template.html as the body. Replace every {column_name} with that row's value.
> If a row has no Day 1 pass, delete the part between "DAY 1 START" and "DAY 1 END";
> do the same for Day 2. Do not change any link.

## Where the QR codes are

- In the mail sheet: `day1_qr_image` and `day2_qr_image` are web addresses of each person's QR.
- As files: **Download all QR images** on `/admin`. Names match `day1_qr_file` and `day2_qr_file`.
