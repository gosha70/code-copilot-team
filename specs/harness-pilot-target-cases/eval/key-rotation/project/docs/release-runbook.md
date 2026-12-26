# Release runbook

Written for the person who publishes the weekly version of Larkspur. It takes
about an hour, most of it waiting.

## 1. Branch

Create the release branch from `main` and push it:

    git switch -c release/1.14 main
    git push -u origin release/1.14

Use the next minor number. A patch release branches from the last tag
instead of from `main`.

## 2. Changelog

Open `CHANGELOG.md`. Move everything under "Unreleased" into a new section
with the version and today's date. Read each line as a gardener would: if it
only makes sense to a developer, rewrite it or drop it. Commit the result on
the release branch.

## 3. Smoke test

Run the smoke test against the staging gardens:

    make smoke REGION=eu-west

It plays one day of recorded sensor readings and compares the watering plans
with the expected ones. It takes about ten minutes. Staging exists in that
one region only, so any other value ends with "no such stack".

If a plan differs, stop and ask in the team channel before you go on.

## 4. Tag

Tag the head of the release branch and push the tag:

    git tag -a v1.14.0 -m "Larkspur 1.14.0"
    git push origin v1.14.0

## 5. Publish

The tag starts the publish job. When it is done, open the web page and check
that the footer shows the new version. Then merge the release branch back
into `main` and post the changelog section in the team channel.

## If you have to undo it

Publish the previous tag again from the job's page. Do not delete the bad
tag: the next version replaces it.
