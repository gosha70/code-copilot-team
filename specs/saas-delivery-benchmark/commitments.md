# Commitments: what was fixed before any run (issue 658)

The task details are private until the report (`spec.md`, "The tasks"). Their
SHA-256 is published here so that a reader can check, once the files are
published, that they were not changed after results were seen. A row counts
from the day its commit was **pushed**, not from the date written in it. Rows
are added, never edited; a changed file gets a new row that says what changed.

| Date | What | SHA-256 |
|---|---|---|
| 2026-12-27 | The private task file: ten tasks, what the checks look for, and the guess of how a plain agent fares as the owner approved it | `d2dc429dad1b99b3edf53026bd3403143c6c5903fc802eb76944528ee4a0cb1d` |
| 2026-12-28 | T1: the brief | `538b7f2d149707c9ebf8c126c66f9644a6cd2580c5683349befeb83c5851fab0` |
| 2026-12-28 | T1: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `b3f528289e51515643936b7cc1267e521390e155f9ee8236feda3cb437a564c6` |
| 2026-12-28 | T2: the brief | `847fb9177c708e735f970fd3b1c6c8951da7d706b3aeface02a98c55047295fe` |
| 2026-12-28 | T2: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `1d831e8b464062f16d3c71ed8645f2aa3017da349e07106a37fff3984bc39afe` |
| 2026-12-28 | T3: the brief | `e81917cbb19373bd49c413629de85c68d91794ca90af013dc962e92d86b8006f` |
| 2026-12-28 | T3: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `84104c69a9ec6a299c23b01c1784e8a408f7a5d1e673c1dae96b3793124aed2c` |
| 2026-12-28 | T4: the brief | `b35a09908b687e366c22ee05552e82481c875e9299f1aed260b16406005f1f41` |
| 2026-12-28 | T4: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `169d0efafc344e2e85bde8c9de5a181e2baef4862d6b5edbbf4975ed4d8c4678` |
| 2026-12-28 | T5: the brief | `f40782f433c1f82113e19e4e9a30de909dcef3855693acba873682a736752a17` |
| 2026-12-28 | T5: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `3a61db7caeeb0008cc3201dbe63a21dd4dba5026dde57c6b0060cea4c0c5888d` |
| 2026-12-28 | T6: the brief | `be783509a475aaf26e49db2bd40c1c3c6b6bb0180c16619badff726c7d7df350` |
| 2026-12-28 | T6: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `de9a85ecc0f5264431f664538c7e20ba53b2114df94814768cb1dc5940c5252e` |
| 2026-12-28 | T7: the brief | `88e5256aff950d37b635eb973742cb4c049945389632b164e519ec3e24f3ed5d` |
| 2026-12-28 | T7: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `12dd26ae4f2af45f0fd7a3ce5ae21b28a701947c1b9ea52295456367c7e4a2a0` |
| 2026-12-28 | T8: the brief | `638af38c9cde90083b0a15f72ee166f354f5a9a9bd3335b8fe990873af706369` |
| 2026-12-28 | T8: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `620bb5621f68f32f520c9985a3f861f346c1dc8c41a464aaed5319a56e300a59` |
| 2026-12-28 | T9: the brief | `87e59c07dce06659330639a513483a49ab0a087f7c944123cddc0bf3a302cd39` |
| 2026-12-28 | T9: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `3e369650ebe93b8aa957d427571867065c49edf00d52af06fedc940b72af605d` |
| 2026-12-28 | T10: the brief | `9a842e009d738ab728c3f6574bf4e75415ccab06414b0a8dca8c5b898b51fbd9` |
| 2026-12-28 | T10: the checks, the reference and the wrong solutions, as `validate` hashes a directory | `1371f3662b1775219e36b7ae3d4b99ecf410325fcc3813c46aeb927d73a555a5` |

The rows of 2026-12-28 are the tasks as the owner signed them. They take the
place of the descriptions in the private task file, which outside review
changed in part; that file's row stays, because it also holds the guess of
how a plain agent fares, written before any run.

This plan's own version is the Git commit that holds this file. The briefs, the
sealed archives and each stage's manifest get their rows before the stage
starts (FR-19).
