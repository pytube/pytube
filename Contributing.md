## How to contribute to pytube

### Local development setup

pytube requires Python 3.11 or greater.

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest
python3 -m flake8 pytube tests
```

If you use `uv` or `direnv`, `.envrc` activates `.venv` automatically.

### Did you find a bug?

* **Ensure the bug was not already reported** by searching on GitHub under [Issues](https://github.com/pytube/pytube/issues).
* If you cannot find an open issue addressing the problem, [open a new one](https://github.com/pytube/pytube/issues/new). Include a clear title and description, a [minimal reproducible example](https://stackoverflow.com/help/minimal-reproducible-example), and the pytube and Python versions.

### Did you write a patch that fixes a bug?

* Open a GitHub pull request with the patch and clearly describe the problem and solution. Reference the relevant issue number if applicable.
* Make sure `python3 -m pytest` and `python3 -m flake8 pytube tests` pass.

### Did you fix whitespace, format code, or make a purely cosmetic patch?

Changes that are purely cosmetic and do not improve stability, functionality, or testability are generally not accepted. Follow the project's `.flake8` settings and `.editorconfig`.

### Do you intend to add a new feature or change an existing one?

* Open an issue using the feature request template to discuss the proposal first.

### Do you have questions about using pytube?

* Ask usage questions on [Stack Overflow](https://stackoverflow.com/questions/tagged/pytube).

### Do you want to contribute to the documentation?

* Submit a pull request against [docs/](https://github.com/pytube/pytube/tree/master/docs). See `.github/workflows/docs.yml` for how multi-language docs are built.

Thanks!
