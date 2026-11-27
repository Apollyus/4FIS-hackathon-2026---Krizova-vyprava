"""Analytická vrstva.  Vlastník: Vojta.

TVRDÉ PRAVIDLO: tyto moduly čtou jen dataset.sqlite (story2data.data.store.open_dataset).
Nesmí importovat nic z engine/, evaluation/ground_truth ani číst _truth/. Jinak je důkaz kruhový.
Výjimka: counterfactual.py (zobrazuje se až PO vyšetřování, jako "odhalení pravdy").
"""
