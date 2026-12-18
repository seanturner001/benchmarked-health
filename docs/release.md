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
