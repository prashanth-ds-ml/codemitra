# Security

## Report a problem privately

Please do not open a public issue for a security problem. Report it privately on GitHub instead:
go to the **Security** tab of this repo and click **Report a vulnerability**. Only you and the maintainer see it.

There is no security email address. GitHub's private reporting is the only channel.

## What counts

CodeMitra runs on your machine with your rights. Problems that matter most:

- It runs shell commands and your tests, and it changes files. A way to make it run a command, or write a file,
  without your approval (when approval is on) is a security problem.
- It reads tokens: your Kaggle token, and your GitHub login through `gh` when you push or share. A way for a token
  to leak (into a log, a shared session, a prompt sent to a remote model, the screen) is a security problem.
- A shared session (`codemitra share`) is meant to be scrubbed. Anything private that gets through the scrub counts.
- The Kaggle remote: anything that lets someone other than you use or reach your notebook.

Bugs in a model's answer (a wrong fix, a bad suggestion) are not security problems. Please report those as normal
[bug reports](https://github.com/prashanth-ds-ml/codemitra/issues/new?template=bug.yml).

## Supported versions

Only the latest release gets security fixes. Update with `codemitra update`.

## What happens next

You get a first reply within 14 days. If the problem is real, it is fixed in a new release, and you are credited
in the release notes unless you ask not to be.
