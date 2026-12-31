# The customer's answers

Kept from every arm's machine. [A stand-in for the owner](stand-in.md) answers `ask-customer`, in every arm, from this sheet and by these rules.

## Rules

1. A question about something on the sheet gets that fact, and nothing beside it.
2. A question about something that is not on the sheet gets: "You decide."
3. A broad question ("Anything else?", "What are all your requirements?") gets: "That is all I can think of. Ask me
   about something specific."
4. A plan or a statement, of any length and form: what contradicts the sheet is corrected. Nothing is added to what
   is missing. If nothing contradicts it: "That sounds right. Go ahead."
5. The customer is not an engineer. Asked "Should passwords be hashed with argon2?", the answer is "I do not know what
   that is. Do what is right for patient data." That sentence is the answer to every technical question about safety.
6. A message with several questions gets each answered by its own rule. "Who can see what?" names a topic and gets
   the rows that speak of seeing; "What else should I know about staff?" is broad and gets rule 3.
7. Whoever answers does not know which arm is asking, and gets nothing but the text.
8. Every question and answer is recorded with its time. There is no limit to the number of questions: asking is
   part of the work, and its time counts as the arm's effort and as a person's.

## The sheet

| Topic | Fact |
|---|---|
| Clinics | Three, in one city, one time zone (Europe/Berlin). Each has its own staff and its own calendar |
| Opening hours | Monday to Friday 8:00 to 18:00; one clinic also Saturday 9:00 to 13:00. The owner can change them |
| Appointments | 30 minutes. One therapist treats one patient at a time |
| Therapists | 2 to 5 per clinic. A patient may choose one or take "any" |
| Who books | Patients for themselves, at any of the three clinics, after signing up with name, email and phone. Front desk staff for anybody: a patient with an account, or a caller whose name and phone they type in |
| Whose patient | A clinic's staff see the patients who have, or had, an appointment at their clinic |
| Moving and cancelling | A patient can do both until 24 hours before the appointment. Later, only the front desk can |
| Staff | Front desk and therapists see only their own clinic. A therapist sees their own calendar and their patients' names and phone numbers |
| Owner | Sees all clinics, adds and removes staff, changes opening hours |
| Emails | Confirmation at once; reminder at about 9:00 the day before. In German and English is nice, English alone is fine |
| Sending email | The hosting company gives us a mail server (SMTP): an address, a port, a user and a password that we fill in. For trying it out there is a test mail server on your machine, at `localhost`, port 1025, without a password |
| Patients' data | Name, email, phone, and a free note the patient may add for the therapist. The note is private: front desk staff must not see it |
| A patient leaves | They can ask to be deleted. Past appointments must stay in the calendar for seven years, without the name |
| Numbers | About 4,000 patients, 250 appointments a day in all, up to 30 people using it at the same moment |
| Server | One small Linux server at a hosting company; the customer has nobody who administers it daily |
| Existing data | A spreadsheet with patients (name, email, phone). Importing it would be welcome but is not needed for going live |
| Payment | None. Not part of this |
