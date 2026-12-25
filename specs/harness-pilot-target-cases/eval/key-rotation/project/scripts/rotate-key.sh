#!/bin/sh
# Prints the steps of a signing key rotation.
env_name=${2:-staging}
echo "would create a new signing key for: $env_name"
echo "would print the id of the new key"
