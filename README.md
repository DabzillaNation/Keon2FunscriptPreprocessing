# Keon2FunscriptPreprocessing Description
The current firmware for the keon 2 is prone to pausing during fast movements, this preprocessing script will limit funscripts to what the keon 2 can currently handle. Hopefully future firmware fixes address these issues.

The Keon 2 currently has 2 limits:
- Max Movement Speed Limit
- BLE command spacing limit

What the script does:
- Leaves normal sections 100% untouched: Any part of the script slower than max_speed_us with spacing >= min_dt_ms is preserved with exact original timestamps and positions.
- Thins ultra-dense ramps: Drops intermediate non-reversal points closer together than min_dt_ms (keeping all peaks and valleys) so BLE isn't flooded.
- Beat-locks rapid jackhammer bursts (dt < min_dt_ms): If a section alternates faster than the Keon 2 can reverse (e.g., 100 ms strokes), it resamples just that burst into smooth alternating strokes spaced at >= min_dt_ms (e.g., ~200 ms half-tempo) while tracking the script's local stroke depth.
- Center-scales & clamps excessive speeds (> max_speed_us): Fast bursts that exceed max_speed_us are scaled symmetrically around their local midpoint (converting impossible full strokes into centered partial strokes instead of slamming into one end or getting rejected by firmware).

The two tuning parameters:
1. **1st number — max_speed_us (default 360, units/sec on 0–100 scale):**
- Caps how fast any single stroke can ask the Keon 2 to move (100 u/s = 1 full 95 mm stroke per second).
- Tuning guide:
  - 340–360: Smoothest for long, sustained rapid bursts (matches your 351 u/s Test B sweet spot).
  - 400–450: Faster punchy strokes, with occasional light skipping only if combined with short dt.
  - \>= 480: Starts to hits the Keon 2's firmware rejection wall (stops moving).

2. **2nd number — min_dt_ms (default 175, milliseconds):**
- Sets the minimum time gap between consecutive actions/reversals.
- Tuning guide:
  - 170–200: Cleanest Polled playback with zero clicking/skipping (175 default).
  - 130–150: Lets faster bursts play closer to original tempo, at the cost of light-to-moderate skipping on sustained sections.
  - \<= 110: Triggers heavy skipping on the Keon 2 even at low speeds.
 
  # How to run this Preprocessing script:
  - Get python script in this repo and go to where you downloaded the script and run the following command on your selected funscript or folder, the only requirement is python, if you don't put in any parameters it will use the defaults 360 and 175 which are a bit conservative:

   `python keon2_prep.py <script_or_folder> [max_speed_us] [min_dt_ms]`

it will output a new funscript with the same name but with _keon2 appended to the end.
  
# Extras:
There's a community patch for initface that allows for faster speeds without dropping strokes allowing for this preprocessing script parameters to be set to 600 120. Just replace the rust_lib_intiface_central.dll in the initface install folder (Only for Intiface Central 3.2.2+46 Windows x64.), I'm sure this one will eventually be added to initface itself: https://drive.google.com/file/d/1YYXv8AkNdNWK3X-4X5mcDBlcL7KEovRr/view?usp=sharing
