# Rotating the signing key

Larkspur signs every watering plan it sends to a valve controller. Rotate the
key twice a year, and at once when someone with access to it leaves.

1. Create the new key:

       scripts/rotate-key.sh --env prod

   It prints the id of the new key.
2. Set `KEY_ID` in `deploy/keys.toml` to that id and deploy.
3. Watch the controllers for an hour. They accept the old key for one day, so
   a controller that was offline still gets its next plan.
