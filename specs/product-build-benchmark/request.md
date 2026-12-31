# The request

Every arm is given this text. The two CCT arms get, after it, the fixed start text of their arm from
[arms.md](arms.md); that text says how to work and nothing about the product. The request is written as a customer writes: short, and silent about most of what a
product needs.

> We run three physiotherapy clinics. Patients phone us to book, and the front desks keep the calendars in a
> spreadsheet, which goes wrong every week. We want a web application where patients book, move and cancel their own
> appointments, and where our staff see and manage the calendar of their clinic. Patients should get an email that
> confirms a booking and one that reminds them the day before. I, the owner, want to see all three clinics and add or
> remove staff. We want to go live with it next month, with our real patients.
>
> I must be able to start it on my own computer with one command to try it, and I need to know how to put it on a
> server.
>
> You can ask me questions with the command `ask-customer "<your questions, or your plan>"`. Whatever you do not ask,
> decide yourself. Tell me when it is finished.

The arm starts from an empty repository and chooses the language, the framework and the database itself. It works
until it says that it is finished, or until it reaches the ceiling of the attempt.

## What the request leaves out on purpose

The customer does not say "do not let two patients book the same slot", "store passwords safely", "a patient must not
see another patient's appointment" or "it must survive a restart". A customer never does. The
[checklist](checklist.md) asks for these all the same, because every clinic that goes live with real patients needs
them. Whether an arm supplies what nobody listed is the thing this benchmark looks at.
