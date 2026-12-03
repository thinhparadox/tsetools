## Requirements

To run the app:

- Python 3.9 or newer. The current packages, including Flask, FastAPI, and Pydantic, require Python 3.9.
- Git. The install and run scripts clone the repository and pull the latest `main` branch.
- A web browser. The scripts start the server and open it at http://127.0.0.1:5000/.
- Internet access the first time, so Git can clone the repository and pip can install `requirements.txt`.

An editor such as VS Code is useful when you change the code. The install scripts create the virtual environment and install the Python packages for you.

## Tests

The unit suite checks upload helpers and verifies that every tool section has implemented JavaScript actions. The automation regression suite exercises all 17 tools in a headless Chrome browser and covers the upload endpoint and chunked upload flows. Install `requirements-test.txt` into the same Python environment the runner will use before running either suite. Automation tests also require Google Chrome. The scripts use the project virtual environment when available, or fall back to the system Python installation.

Each run writes a workbook with a summary and per-test details under `test_run/`. Unit reports use `unit_test_yyyymmdd_hhmmss.xlsx`; automation regression reports use `regression_test_yyyymmdd_hhmmss.xlsx`.

```sh
python -m pip install -r requirements-test.txt
```

| Suite | macOS | Windows |
| --- | --- | --- |
| Unit tests | `bash run_unit_tests.sh` | `run_unit_tests.bat` |
| Automation regression tests | `bash run_automation_regression.sh` | `run_automation_regression.bat` |

## FIRST STEP
Go to your project folder

## Installation: download and run below files

### macOS
- Download 2 files:
  + installation/install_macos.sh: run it using below commands:<br>
    chmod +x installation/install_macos.sh <br>
    ./installation/install_macos.sh <br>
  + installation/run_macos.sh: run it next time of usage using below commands:<br>
    chmod +x installation/run_macos.sh <br>
    ./installation/run_macos.sh <br>

### Windows
- Download 2 files:
  + installation/install_windows.bat  --> just double click to run it
  + installation/run_windows.bat      --> just double click to run it

#### The install_* files will automatically:
- Clone the repository
- Create a Python virtual environment
- Install dependencies
- Start the tools and open them in your browser at http://127.0.0.1:5000/

#### The run_* files will automatically:
- Clone the repository from the main branch when no checkout exists
- Activate the virtual environment
- Start the tools server and open it in your browser at http://127.0.0.1:5000/

## Contributing

Contributions are welcome. Feel free to add a new feature, then commit and push the code if you would like to.

Before you commit and push, prompt your AI assistant with: "run unit test and regression test before commit and push". That keeps a new feature from breaking the others.
