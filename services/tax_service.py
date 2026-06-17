"""
Simplified illustrative Irish PAYE/USC/PRSI estimate (2024/25-era bands).
NOT tax advice — for personal budgeting only.
"""

STANDARD_RATE_CUTOFF_ANNUAL = 42000
STANDARD_RATE = 0.20
HIGHER_RATE = 0.40

PERSONAL_TAX_CREDIT_ANNUAL = 2000
PAYE_TAX_CREDIT_ANNUAL = 2000

# USC bands (annual)
USC_BAND_1_LIMIT = 12012
USC_BAND_2_LIMIT = 27382
USC_RATE_1 = 0.005
USC_RATE_2 = 0.02
USC_RATE_3 = 0.04

PRSI_WEEKLY_THRESHOLD = 352
PRSI_RATE = 0.041

PERIOD_FACTORS = {'weekly': 52, 'fortnightly': 26, 'monthly': 12}

DISCLAIMER = (
    "Estimate only, based on simplified standard PAYE/USC/PRSI rates. "
    "Not tax advice — your actual take-home pay may differ."
)


def estimate_net_pay(gross_amount, period='weekly'):
    """
    gross_amount: gross pay for the given period (euros)
    period: 'weekly' | 'fortnightly' | 'monthly'
    """
    factor = PERIOD_FACTORS.get(period, 52)
    annual_gross = gross_amount * factor

    # Income tax — standard rate up to cutoff, higher rate above
    if annual_gross <= STANDARD_RATE_CUTOFF_ANNUAL:
        tax = annual_gross * STANDARD_RATE
    else:
        tax = (STANDARD_RATE_CUTOFF_ANNUAL * STANDARD_RATE +
               (annual_gross - STANDARD_RATE_CUTOFF_ANNUAL) * HIGHER_RATE)
    tax = max(0, tax - PERSONAL_TAX_CREDIT_ANNUAL - PAYE_TAX_CREDIT_ANNUAL)

    # USC — banded
    usc = 0
    if annual_gross > 0:
        b1 = min(annual_gross, USC_BAND_1_LIMIT)
        usc += b1 * USC_RATE_1
        if annual_gross > USC_BAND_1_LIMIT:
            b2 = min(annual_gross, USC_BAND_2_LIMIT) - USC_BAND_1_LIMIT
            usc += b2 * USC_RATE_2
            if annual_gross > USC_BAND_2_LIMIT:
                b3 = annual_gross - USC_BAND_2_LIMIT
                usc += b3 * USC_RATE_3

    # PRSI (Class A1: charged on full amount once weekly earnings exceed threshold)
    weekly_gross = annual_gross / 52
    prsi = annual_gross * PRSI_RATE if weekly_gross > PRSI_WEEKLY_THRESHOLD else 0

    total_deductions_annual = tax + usc + prsi
    net_annual = annual_gross - total_deductions_annual

    return {
        'period': period,
        'gross': round(gross_amount, 2),
        'income_tax': round(tax / factor, 2),
        'usc': round(usc / factor, 2),
        'prsi': round(prsi / factor, 2),
        'net': round(net_annual / factor, 2),
        'disclaimer': DISCLAIMER
    }
