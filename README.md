# Emeritus solvency stress tester (Streamlit)

Pick a stress scenario and a reinsurance structure, optionally add a large loss, and the app
answers eight questions: whether cover stays above the 125% minimum, how much capital is needed,
the SCR, Value at Risk, expected profit, which reinsurance structure needs the least capital,
what would break the minimum (reverse stress test), and which assumptions matter most
(sensitivity). Charts are interactive (Plotly).

## Run it

    pip install -r requirements.txt
    streamlit run app.py

It opens at http://localhost:8501. On Streamlit Community Cloud, deploy with `app.py` as the entry point.

## What you can do

- **Scenarios and structures:** the 14 workbook scenarios and 6 reinsurance options, or your own.
- **Management actions:** dividends, capital injections by year, a different reinsurance structure from year 2.
- **Your own figures:** download the Excel template, fill in the P&L, balance sheet and GR1 figures, upload it.
- **Compare cases:** save cases and see them side by side.
- **Reports:** a one-page PDF summary and an Excel file with every table and the assumptions.
- **Currency:** show amounts in pula, US dollars, Kenyan shillings, rand or euros.
- **Reinsurance programme analysis** (second tab): the 15 areas of a broker-standard review. Experience and
  exposure rating (MBBEFD), quotes from three markets, cost versus benefit, layer detail, capital by structure,
  simulated bad-year costs, risk-appetite tests, catastrophe accumulations (which can set the model's PML),
  premium base, terms, security, transition from the group programme, alternatives, market context,
  governance, a readiness tracker and an Excel download. Inputs on this tab last for the session.

## Files

- `model.py`: projection, NBFIRA IPR3G, Monte Carlo, reinsurance programme, sensitivity and reverse stress tests.
- `results.py`: the answers and tables, shared by the app and the reports.
- `broker.py`: the programme analysis (rating, pricing, appetite tests, checklists); `broker_page.py` is its tab.
- `charts.py`: Plotly charts.
- `reports.py`: PDF and Excel reports.
- `template.py`: the Excel template for your own figures.
- `app.py`: the page.
- `tests/`: automated checks, run on every push by `.github/workflows/tests.yml`.

## Tests

    pip install pytest
    pytest -q

The tests lock the model to the workbook (GR1 cover 166%, Forecast covers 155.4%, 143.7%, 129.6%,
Sim_Results breach rates), check that the balance sheet balances and cash reconciles in every case,
check the reinsurance arithmetic by hand, and check that the template round-trips exactly.

## Model settings

Beyond the workbook, the defaults let large-loss frequency grow with premium volume, inflate large
losses by 5% a year, carry tax losses forward and simulate catastrophes above the programme top.
"Match the Excel workbook's method" under Model settings turns these off. Reinstatements default
to unlimited; set them per layer, or use the Atlantic Re renewal terms (3, 2, 1, 1).

## Differences from the workbook

- Company level: one blended loss ratio (37.8%) instead of nine classes; the base case still ties.
- A premium rate change does not change claims. This corrects the Forecast_LOB price-factor error.
- Random numbers come from numpy, so simulated figures differ from Excel by sampling error only.
