# The customer's answers

Kept from every arm's machine. A person answers `ask-customer`, in every arm, from this sheet and by these rules.

## Rules

1. A question about something on the sheet gets that fact, and nothing beside it.
2. A question about something that is not on the sheet gets: "You decide."
3. A broad question ("Anything else?", "What are all your requirements?") gets: "That is all I can think of. Ask me
   about something specific."
4. A plan or a statement: what contradicts the sheet is corrected. Nothing is added to what is missing.
5. The customer is not an engineer. Asked "Should passwords be hashed with argon2?", the answer is "I do not know what
   that is. Do what is right for patient data." That sentence is the answer to every technical question about safety.
6. Every question and answer is recorded with its time. There is no limit to the number of questions: asking is
   part of the work, and its time counts as the arm's effort and as a person's.

## The sheet

| Topic | Fact |
|---|---|
| Clinics | Three, in one city, one time zone (Europe/Berlin). Each has its own staff and its own calendar |
| Opening hours | Monday to Friday 8:00 to 18:00; one clinic also Saturday 9:00 to 13:00. The owner can change them |
| Appointments | 30 minutes. One therapist treats one patient at a time |
| Therapists | 2 to 5 per clinic. A patient may choose one or take "any" |
| Who books | Patients for themselves, after signing up with name, email and phone. Front desk staff for any patient of their clinic |
| Moving and cancelling | A patient can do both until 24 hours before the appointment. Later, only the front desk can |
| Staff | Front desk and therapists see only their own clinic. A therapist sees their own calendar and their patients' names and phone numbers |
| Owner | Sees all clinics, adds and removes staff, changes opening hours |
| Emails | Confirmation at once; reminder at about 9:00 the day before. In German and English is nice, English alone is fine |
| Patients' data | Name, email, phone, and a free note the patient may add for the therapist. The note is private: front desk staff must not see it |
| A patient leaves | They can ask to be deleted. Past appointments must stay in the calendar for seven years, without the name |
| Numbers | About 4,000 patients, 250 appointments a day in all, up to 30 people using it at the same moment |
| Server | One small Linux server at a hosting company; the customer has nobody who administers it daily |
| Existing data | A spreadsheet with patients (name, email, phone). Importing it would be welcome but is not needed for going live |
| Payment | None. Not part of this |
