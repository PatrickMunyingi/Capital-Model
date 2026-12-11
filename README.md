# Emeritus solvency stress tester (Streamlit)

Pick a stress scenario and a reinsurance structure, optionally add a large loss,
and the app answers six questions: whether cover stays above the 125% minimum,
how much capital is needed, the SCR, Value at Risk, expected profit, and which
reinsurance structure needs the least capital.

## Run it

    pip install -r requirements.txt
    streamlit run app.py

It opens at http://localhost:8501. To share it, push these files to a GitHub
repository and deploy it on Streamlit Community Cloud with app.py as the entry point.

## Files

- `model.py`: the calculation engine (projection, NBFIRA IPR3G, Monte Carlo). No Streamlit code, so it can be tested or reused on its own.
- `app.py`: the page layout and questions.

## Checks

With the workbook defaults the model reproduces the Excel Forecast sheet:
PCT cover 166.2% (2025), 155.4%, 143.7%, 129.6%, and GR1 Statement 8 PCT of P26,849k.
With randomness switched off the simulation returns the Forecast exactly.

## Differences from the workbook

- Company level: one blended loss ratio (37.8%) instead of nine classes; the base case still ties.
- A premium rate change does not change claims. This corrects the Forecast_LOB price-factor error.
- Random numbers come from numpy, so simulated figures differ from Excel by sampling error only.
