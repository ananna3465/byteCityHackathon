---
title: Night Watch
emoji: 🌙
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
---

# Night Watch

A runnable Python service for the RUET Byte City AI Hackathon. Start with the seven-event public fixture. The hidden nights use different wording, thresholds and rules.

## 1. Open the project on Windows

Extract the ZIP. Open the folder containing server.py in VS Code, then choose Terminal → New Terminal. Run `py --version`. Use Python 3.10 or newer. If the Python launcher is missing, try `python --version` and substitute `python` for `py` in every command.

## 2. Start your bank

Run `py server.py`. Leave this terminal open. Visit http://127.0.0.1:8000/health in your browser. A successful response contains `{"status":"ok"}`. The local server uses Python's standard library.

## 3. Test Night 0

Open a second terminal in the same folder. Run:

```powershell
py replay.py
py -m unittest -v
```

Look for `7/7 practice deliveries passed.` and `OK`. The replay creates a fresh session each time and sends sequence 4 ahead of sequence 3 using parallel requests. A plain sequential replay in arrival order would wait at event 4 and trigger the gap timer.

## 4. Follow one payment through the code

1. **server.py** receives JSON at POST /decide. GET /health answers the readiness check.
2. **validation.py** checks the event fields. An invalid event leaves its sequence number available for a corrected request.
3. **bank.py** selects the night using session_id. A per-night lock protects balances. The service buffers arrivals until their sequence comes up, caches replies for duplicates, and skips gaps after the configured timeout.
4. **rules.py** compiles English at the start of the night and on a rules update. Numeric thresholds come from the text. Conditions are evaluated against the current event and its earlier history.
5. **facts.py** computes each requested fact, including how many failed logins that customer had in a time window. Only valid, processed events contribute.
6. **bank.py** applies the result. An incoming payment credits the account. A freeze or inadequate balance can stop an outgoing payment before rules run. A final HOLD reserves funds. An analyst can release that reservation or capture the payment.

For the public transfer, two failed logins are inside the 45-minute window. The SIM swap was 15 minutes ago. The transfer is 15,000 Taka, and the account had zero outgoing payments in the previous 10 minutes. The decline rule misses and the hold rule matches. The available balance falls from 80,000 to 65,000.

## 5. Test the free English parser

Run `py check_compiler.py` from the second terminal. It sends a fresh rule about the Taka value of a payment. Look for `Compiler check passed: 900 approved, 901 held.` Each request goes to the Night Watch server. The server compiles the rule locally using Python. You need no card, model download, API key or paid account.

The local compiler supports condition groups, quoted lists, typed comparisons and published time windows. Natural names for facts and window descriptions are in vocabulary.py. Add additional aliases there or in COMMON in rules.py, restart the server and test both sides of a boundary. For history-dependent clauses, extend local_leaf. The parser covers a subset of the competition grammar. Unsupported wording results in a 422 compilation error. The hidden nights are unavailable.

## 6. Put the project on GitHub

In GitHub create a repository called night-watch. Use Add file → Upload files, or push with Git. Upload the extracted source with server.py, requirements.txt and the practice directory directly at the repository root. Keep the practice folder structure. A private repo must be shared with the organiser's GitHub account.

## 7. Deploy on Hugging Face Spaces

Create a public Docker Space called night-watch, select Blank and CPU Basic (free). Open Files, choose Add file and Upload files, and add the contents of this folder at the repository root. Commit the files. When the Space shows Running, open the app in its own tab and copy the HTTPS address that ends in .hf.space.

## 8. Verify and submit

Open /health at the public address. In your local project terminal run these commands with the real base address.

```powershell
py replay.py https://YOUR-SPACE.hf.space
py check_compiler.py https://YOUR-SPACE.hf.space
```

Submit the public base address, the GitHub repository and your explanation video through the organisers' form. The submission deadline is 10 PM Bangladesh time on 10 December 2026. Keep the Space running through 10 PM on 12 December. Avoid restarting it during evaluation because each simulated night is kept in memory. The free host can sleep after prolonged inactivity.

With overlapping matched rules, this implementation uses DECLINE before HOLD before APPROVE and collects distinct non-NONE reasons in evaluation order. This is an implementation assumption where the supplied examples leave ties unclear.
