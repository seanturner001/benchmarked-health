# Before the first public release

- Create a new empty repository with a fresh history. If starting from this ZIP, unpack it into an empty folder outside all other repositories. Run the three checks in CLAUDE.md, then use the local commands below. The ZIP contains source files only.
- Review every file, generated page, previous commit, binary and CI log for rights, secrets, identifiers, restricted data and accidental private imports. Use an independent reviewer. Check the name, choose licenses for code and fixtures, add the terms, contributor policy and security contact, then update the preview notice. No license has been selected in this snapshot.
- Confirm that real health records, operational rules, private answers, external runtime traces and deployment keys are absent. Exposed answer keys belong exclusively to these practice cases. Keep evaluation receipts, reviewer identities and all sealed materials elsewhere.
- Test from a clean checkout with networking disabled. Verify the preview agrees with the fixtures and the instructions. Identify the organizer and any evaluated products it owns. Label the site as practice only. Maintain versioned fixes and a public correction process.
- After approval, publish a reviewed release separately. No automated publishing step is provided.

```sh
git init -b main
git add .gitattributes .gitignore README.md CLAUDE.md bench.py make_preview.py evaluate.py harness agents site docs packs tests index.html
git diff --cached --check
git diff --cached --stat
```

Inspect the staged changes and use your own configured Git identity for the first commit. The ignore file is a convenience. Always review the actual patch.

## Before publishing any AI agent result

No AI agent result is published until all of these hold:

1. A private dry run of a real agent, Amandil's first, has been scored and reviewed by the maintainers as described in [dry-run.md](dry-run.md): format, outcomes, separate tallies, notes and labels.
2. Any problem the dry run found in a pack or the scorer has been fixed in a new version, and the dry run repeated on that version.
3. The pack has the validation level the result will claim, from `docs/reviews/log.json`. A practice pack's results are always labelled practice.
4. The result carries its evidence label (self-reported until independently checked), the model snapshot, the context condition and, for Amandil's agents, the sponsor label.
5. The decision to publish is recorded with the run record fingerprints.
