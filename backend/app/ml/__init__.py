"""The machine learning engine. Plain Pandas, NumPy and scikit-learn: no database, no HTTP.

Everything here takes a "panel": one row per calendar day, one column per series (total
revenue, or units of one product). NaN means "not known", which is different from 0.
"""
