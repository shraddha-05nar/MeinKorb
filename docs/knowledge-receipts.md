# Receipt capture and extraction

Photograph a receipt flat and well-lit, with all four corners visible. Original mode retains the uploaded image geometry. Auto straighten detects a four-corner boundary with Canny edges and contour approximation. When it cannot find a valid quadrilateral, keep the original or use manual crop.

Adaptive threshold uses local contrast and can help uneven lighting; fixed threshold uses one global value. A cleaner-looking image is not necessarily more accurate. Compare OCR against actual printed items and prices.

The printed total must come from the receipt, never inferred from the extracted items. If the total differs, inspect omitted products, discounts, deposits, quantities and OCR errors. Negative discounts are financial adjustments, not inventory.

German supermarket product aliases suggest English names and categories. A fuzzy score is a similarity heuristic, not probability. Confirm the corrected name, brand, pack size and unit; different products must not be blindly merged.
