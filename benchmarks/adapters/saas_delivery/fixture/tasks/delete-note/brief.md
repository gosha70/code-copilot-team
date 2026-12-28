# Delete a note

- **R1.** `DELETE /notes/<id>` answers 204, and the note is no longer listed.
- **R2.** `DELETE /notes/<id>` for a note that does not exist answers 404.

Other notes stay as they are. Run the project's tests with
`python3 -m unittest`.
