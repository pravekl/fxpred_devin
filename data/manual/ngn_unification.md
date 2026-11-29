# Nigeria FX market unification

**Date: 2023-06-14** (Wednesday). Effective immediately on announcement.

## Primary source (CBN)
- CBN Press Release, "Operational Changes to the Foreign Exchange Market", ref. `CCD\PR\GEN\01\14-06-2023`, document date 14/06/2023.
  PDF: https://www.cbn.gov.ng/Out/2023/CCD/Operational%20Changes%20to%20FX%20Market.pdf
  Listing (date + ref): https://www.cbn.gov.ng/api/GetAllPressReleases (record id 7128), shown on https://www.cbn.gov.ng/Documents/pressreleases.html
  Text (page 1): "The Central Bank of Nigeria (CBN) wishes to inform all authorized dealers and the general public of the following
  immediate changes to operations in the Nigerian Foreign Exchange (FX) Market: Abolishment of segmentation. All segments are now
  collapsed into the Investors and Exporters (I&E) window. ... Re-introduction of the 'Willing Buyer, Willing Seller' model at the I&E Window."
- Follow-up CBN Q&A "Understanding the operational changes to the foreign exchange market" (ref. FMD/IE/001/2023, dated 16/06/2023):
  https://www.cbn.gov.ng/Out/2023/CCD/Q%20and%20A%20on%20the%20New%20A%20and%20E.pdf
  "This means all eligible FX transactions in the market shall only be done via the I&E window, all other windows cease to exist."

## Corroboration in the data
CBN official NGN/GBP central rate (https://www.cbn.gov.ng/api/GetAllExchangeRates, also served by Frankfurter `providers=cbn`):
| date | NGN per GBP (central) | NGN per USD (central) |
|---|---|---|
| 2023-06-09 (last pre-unification row) | 581.5161 | 462.8800 |
| 2023-06-14 (first post-unification row) | 799.7583 | 632.2700 |
(2023-06-12 was Democracy Day holiday; no CBN row on 2023-06-12/13.)

## Caveats / unverified
- Page 2 of the press-release PDF is a JBIG2 scan that could not be decoded here; the 14 June 2023 date is taken from CBN's own
  document listing (`documentDate` and `refNo` fields), not read off the signed page.
- The press release does not use the word "unification"; that is the common description of "abolishment of segmentation".
