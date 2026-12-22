# Proofs dashboard

Open **Proofs** in the read-only cloud preview. The two reports have independent timestamps. The native report shows the latest main run of the Rattle proof workflow on abhinair7/RattleOS-Core, including its commit and link. A queued run supplies no compiler verdict. A successful run covers its recorded revision only.

Run the following from the project root with the pinned references and local tools installed. GitHub reads require an authenticated GitHub CLI with Actions read access.

```sh
python3 ci/verification.py --local
python3 ci/verification.py --github --watch
```

The first command executes local checks and saves their logs under .build/evidence. The second reads workflow metadata every 90 seconds until completion. Omit --watch for one snapshot. Neither command dispatches a job. The preview polls the report files every 15 seconds. If the collector stops, check the timestamp and follow the GitHub link for newer information.

The preview reads only bounded JSON snapshots. It cannot run these commands. A local report is a developer aid and can be edited by the machine owner. For release review, inspect the workflow, source revision, proof logs and executable hashes directly.
