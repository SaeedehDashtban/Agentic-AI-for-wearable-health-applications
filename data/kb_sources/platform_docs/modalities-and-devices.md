# Modalities, devices and units (mock Technohealth platform)

## Devices
Two wearables are simulated. The Fitbit device records heart rate and steps. The Empatica device records electrodermal activity (EDA) and skin temperature. Sleep sessions come from the Fitbit device and medication intake comes from an app log.

## Heart rate and steps
Heart rate is stored in beats per minute (bpm) at a resolution of one sample per minute. Steps are stored as a count per minute, and daily step totals are derived from them.

## EDA and skin temperature
EDA is stored in microsiemens as one-minute aggregates (mean and maximum), because the raw device rate is much higher than needed for weekly analysis. Skin temperature is stored in degrees Celsius as one-minute aggregates.

## Sample quality
Every sample carries a quality label: ok, artifact or imputed. Samples marked as artifacts are excluded from the analysis.

## Status of these definitions
These definitions describe the local mock of the Technohealth platform. They are assumptions until the real platform's documentation is available.
