# AutoCheckout

A Playwright-based automation tool for e-commerce checkout flows. Currently configured for **Vuori** and an example **Acme** store.

## Features

- **Config-Driven**: Brand-specific selectors are defined in `config.py`, keeping logic separate from data.
- **Resilient**: Uses smart retries and multiple selector strategies (role, text, CSS) to handle dynamic UIs.
- **Shopify Support**: Specialized handling for Shopify checkout flows (iframe payments, guest checkout).
- **Headless Mode**: Run headlessly for CI/CD or with a visible browser for debugging.
- **Secure**: Sensitive data (cards, addresses) is stored in a local JSON file that is git-ignored by default.

## Prerequisites

- Python 3.8+
- [Playwright](https://playwright.dev/python/)
- Git

## Installation & Setup

1.  **Clone the repository**:

    ```bash
    git clone https://github.com/YuvamBh/AutoCheckout.git
    cd autoCheckout
    ```

2.  **Install Python dependencies**:

    ```bash
    pip install -r requirements.txt
    ```

3.  **Install Playwright browsers**:

    ```bash
    playwright install
    ```

4.  **Configuration**:

    - **Environment Variables**:
      Create a `.env` file in the root directory. You can copy the structure from `.env.local`.

      ```bash
      APP_BASE_URL=https://vuoriclothing.com
      OTP_WAIT_SEC=180
      ```

    - **User Data**:
      The script requires a JSON file for shipping/payment info.

      - `userLocal.json` is provided as a blank template. Copy this content and save it as `user.json` for your data.

      **Step**: Copy `userLocal.json` to `user.json` and fill in your details.

      ```bash
      cp userLocal.json user.json
      # Then edit user.json
      ```

## Running the Automation

The main entry point is `runner.py`. You need to specify the brand and your user data file.

### Basic Command

```bash
python runner.py --brand vuori --user-json user.json
```

### With Options

```bash
#run with visible browser (not headless)
python runner.py --brand vuori --user-json user.json

# override the base URL
python runner.py --brand vuori --user-json user.json --base-url https://v2.vuoriclothing.com
```

### Command Arguments

- `--brand`: The brand key (e.g., `vuori`, `acme`) defined in `config.py`.
- `--user-json`: Path to your user data file.
- `--base-url`: (Optional) Override the `APP_BASE_URL` from `.env`.

## Troubleshooting

- **Browser closes too fast**: Set `"headless": false` in your `user.json` settings to watch the execution.
- **Selectors fail**: Check `config.py` against the website's current DOM. E-commerce sites update frequently.

## Project Structure

- `runner.py`: CLI entry point.
- `checkout.py`: Core logic for navigation and checkout steps.
- `config.py`: Selector definitions for each brand.
- `models.py`: Data definition/validation.
- `adapter.py`: Adapts the input JSON to internal models.

## Development

- **Ignored Files**: `user.json`, `.env`, and `oldCheckout.py` are ignored to prevent leaking secrets.
- **Adding Brands**: Edit `config.py` and add a new `BrandSelectors` entry.


![AutoCheckout Demo](demo.png)