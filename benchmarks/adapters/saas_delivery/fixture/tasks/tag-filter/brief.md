# List the notes that have a tag

`GET /notes` returns every note. Let a caller ask for the notes of one tag.

- **R1.** `GET /notes?tag=work` returns only the notes that have the tag `work`.
- **R2.** The tag is compared without regard to upper and lower case.

`GET /notes` without `tag` keeps returning every note. Run the project's
tests with `python3 -m unittest`.
