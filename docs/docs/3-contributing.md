---
description: Contribution guide with setup & test instructions
hide:
  - navigation
---

# Contributing

This maintained fork uses the current [development guide](https://github.com/girtsn/mypyllant-component/blob/main/docs/development.md)
and repository AGENTS.md. Keep generated auth, tokens, databases and household
exports local; share synthetic minimized fixtures and review diagnostic logs
for private identifiers before posting them. No raw development config archive
is needed for a bug report.

## Debugging

When debugging or reporting issues, turn on debug logging by adding this to your `configuration.yaml`
and restarting Home Assistant:

```yaml
logger:
  default: warning
  logs:
    custom_components.mypyllant: debug
    myPyllant: debug
```

Then you can check for errors in [System :material-arrow-right: Logs](https://my.home-assistant.io/redirect/logs/)
and attach the logs when [creating an issue](https://github.com/signalkraft/mypyllant-component/issues/new?assignees=&labels=&projects=&template=bug_report.md&title=).

If you would like to see a value added to the integration, check if it's available when you [generate test data](#contributing-test-data).


### Contributing Test Data

Because the myVAILLANT API isn't documented, you can help the development of this library by contributing test data:

=== "Home Assistant Service"

    Go to Developer Tools :material-arrow-right: Services and select `mypyllant.generate_test_data`.
    Then call the service and copy the resulting output.

    [![Open your Home Assistant instance and show your service developer tools with a specific service selected.](https://my.home-assistant.io/badges/developer_call_service.svg)](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.generate_test_data)

=== "Shell"

    ```shell
    uv run -m myPyllant.tests.generate_test_data -h
    uv run -m myPyllant.tests.generate_test_data username password brand --country country
    ```

=== "Docker"

    ```shell
    docker run -v $(pwd)/test_data:/build/src/myPyllant/tests/json -ti ghcr.io/signalkraft/mypyllant:latest python3 -m myPyllant.tests.generate_test_data username password brand --country country
    ```
    
    With docker, the results will be put into `test_data/`.

Keep generated exports local for review. Convert any proposed contribution to
a synthetic minimized fixture, verify it contains no account/device/household
identifiers or tokens, and only then open an appropriate upstream library PR.
Never upload a raw HA configuration, auth store or Recorder database.

## Contributing to the HA Component

!!! warning

    Use the interpreter in `.python-version` (Python 3.14.2) and [uv](https://docs.astral.sh/uv/getting-started/installation/)

Fork and clone the [maintained mypyllant-component repository](https://github.com/girtsn/mypyllant-component), then from
within the directory run:

```shell
scripts/setup
uv run pytest
# Make your changes
git commit -m ...  # Code formatting, analysis, and tests are run automatically before the commit
```

If you also need to modify the underlying [myPyllant library](https://github.com/signalkraft/mypyllant),
clone & install it in editable mode in `mypyllant-component`:

```shell
# From within the mypyllant-component directory
git clone https://github.com/signalkraft/myPyllant.git ../myPyllant
uv pip install -e ../myPyllant
# Run with --no-sync, or uv will remove the local package again
uv run --no-sync pytest
```

### VSCode and Docker development

Use the canonical [isolated development guide](https://github.com/girtsn/mypyllant-component/blob/main/docs/development.md#isolated-development-environment).
VSCode uses the same uv setup and pinned interpreter. Docker uses a pinned HA
image, loopback-only port 18123 and a separate named development volume.

```sh
docker compose up --detach
```

Open <http://127.0.0.1:18123> and complete fresh HA onboarding. No credentials
or real cloud config are injected by an environment file, and the historical
`test`/`test` archive is not loaded. Configure a real Vaillant account only
through this development instance's UI when explicitly needed. For editable
myPyllant library work, use the native uv flow above; Docker normally uses the
integration's declared library requirement and needs no sibling checkout.

`docker compose down` retains development state. See the canonical guide before
an intentional development-volume reset; never reuse production volumes.

### Updating Documentation

In the component repository, run:

```shell
docker build -t mkdocs -f docs/Dockerfile .
docker run -v $(pwd)/docs:/docs -ti mkdocs build
```


![Default Dashboard Screenshot](assets/default-dashboard.png)

## Contributing to the underlying myPyllant library

The [upstream library repository](https://github.com/signalkraft/myPyllant)
owns its Python/tooling requirements and contribution process. Follow its current
`pyproject.toml`, lockfile and contributor instructions rather than applying a
second environment recipe from this fork. The optional editable-library flow
above keeps local experiments separate from a dependency release.

### Supporting new Countries

The myVAILLANT app uses Keycloak and OIDC for authentication, with a realm for each country and brand.

To find the correct URL for a new country:

1. Log out in the myVAILLANT app
2. Open the login page in the app. If it directly logs you in without showing a login form, you may need to log out in your mobile browser. For Vaillant in Germany on https://myvaillantweb.de/
3. Share the login URL in a [new issue](https://github.com/signalkraft/mypyllant-component/issues/new/choose), but remove everything after `/auth`
4. If you can't find the URL or an option to share, look for a way to open the page in your default browser and share from there

There is also a script to check which countries are supported, based on a list of all country names:

```shell
uv run -m myPyllant.tests.find_countries
```

Copy the resulting dictionary
into [src/myPyllant/const.py](https://github.com/signalkraft/myPyllant/blob/main/src/myPyllant/const.py)

::: myPyllant.tests.find_countries.main
    options:
        show_source: true
        heading_level: 0

### Adding new API endpoints

If your myVAILLANT app has more features than this integration, chances are you have a more complex system then me.
You can reverse engineer the API endpoints and open an issue with the requests + responses.
See [Reverse Engineering](3-reverse-engineering.md) for a tutorial.

### Running commands on your Home Assistant installation in Docker

If you're using this component in a Home Assistant installation that uses docker compose, you can run these commands
directly (from the folder that contains your `docker-compose.yml`):

```shell
docker compose exec homeassistant python3 -m myPyllant.tests.generate_test_data username password brand --country country
# Note the output folder
docker compose cp homeassistant:<testdata folder> .
# Test data will be copied to your current directory
```

## Acknowledgements

* Auth is loosely based on [ioBroker.vaillant](https://github.com/TA2k/ioBroker.vaillant)
* Most API endpoints are reverse-engineered from the myVaillant app, using [mitmproxy](https://github.com/mitmproxy/mitmproxy)
* Logo based on [Hase Icons erstellt von Freepik - Flaticon](https://www.flaticon.com/de/kostenlose-icons/hase) & [Ouroboros Icons erstellt von Freepik - Flaticon](https://www.flaticon.com/de/kostenlose-icons/ouroboros).
