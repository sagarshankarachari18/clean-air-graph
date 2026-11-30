# Data Quality Audit - Riga PM2.5 Data

## 1. Introduction

As part of the Clean Air Graph project, we collected and prepared PM2.5 air-quality data for Riga from two main sources: the European Environment Agency (EEA) and Sensor.Community.

The purpose of this work was to understand what data was available, check its quality, identify missing or invalid measurements, and prepare the datasets for further analysis in our Neo4j graph database.

## 2. EEA data collection and cleaning

We started by exploring the EEA air-quality metadata and identifying available PM2.5 measurements for Riga. We downloaded two datasets: one containing daily measurements and another containing hourly measurements.

After inspecting the data, we found:

- The daily dataset contained 3,286 records, of which 2,939 were retained after cleaning.
- The hourly dataset contained 35,064 records, of which 34,354 were retained.
- In total, we inspected 38,350 records and kept 37,293 for further use.
- Overall, 1,057 records were excluded during the cleaning process.

During the hourly data cleaning, 583 records were marked as invalid in the original dataset. We also found 127 negative measurements that were marked as valid by the source. We excluded these negative values as part of our project's cleaning rules.

One issue we identified is that the EEA metadata does not currently provide verified coordinates for the relevant Riga monitoring station. This means the exact geographical location of the station still needs further investigation.

## 3. Sensor.Community data collection

To complement the EEA measurements, we also explored Sensor.Community as an additional source of PM2.5 data.

We identified eight SDS011 sensors in the Riga area and collected their available historical measurements for November 2026.

The final combined dataset contains **120,163 measurement records**. During the collection process, four archive downloads initially failed because of connection problems. We retried them later and successfully recovered all four.

This gave us a more complete dataset for the next stages of the project.

## 4. Converting measurements into hourly averages

Sensor.Community provides individual measurements at different times, so we needed to transform them into hourly averages to make them more useful for our analysis.

We processed the P2 measurements separately for each sensor and calculated the average value for every hour in which readings were available.

We selected a minimum of six readings per hour as our project's quality threshold. Hours with fewer than six readings are marked as invalid, while hours with sufficient readings are marked as valid.

The final results are:

- Total observed hourly records: 4,395.
- Valid hourly records: 4,393.
- Invalid hourly records: 2.

This approach gives us a consistent hourly format that can later be used to analyse pollution levels and possible pollution episodes.

## 5. Checking missing hours

We also checked how many hourly measurements were missing for each sensor.

For the period from 1 to 29 November 2026, each sensor could potentially have 696 hourly records. With eight sensors, this gives us 5,568 expected sensor-hour records.

Our audit found:

- Expected sensor-hours: 5,568.
- Hourly records available: 4,395.
- Missing hourly records: 1,173.

Instead of treating missing measurements as zero pollution, we added the missing hours to the complete hourly dataset and marked them as invalid, with no PM2.5 average.

This is important because an hour without a measurement does not mean that the air was free from pollution. It simply means that no reading was available for that period.

## 6. Sensor location information

We also collected and documented the geographical coordinates of the eight Sensor.Community sensors.

However, not all locations have the same level of accuracy:

- Three sensors have coordinates marked as exact (`exact_location = 1`).
- Five sensors have approximate coordinates (`exact_location = 0`).

This distinction is important for the geographical part of our project, especially when connecting sensors to Riga's districts. Approximate locations should be treated with caution when assigning sensors to district boundaries.

## 7. Additional observations during data inspection

While checking the measurements, we noticed that sensor 59265 reports much more frequently than the other sensors.

It produces approximately 109 readings per hour, with a typical time interval of around 32 seconds between measurements. We checked for duplicate timestamps but did not find any.

We also observed a maximum P2 value of 169.52 for this sensor. We have kept this value in the dataset rather than removing it automatically. Both the unusually high reporting frequency and the high measurement value are documented for further investigation.

## 8. Data limitations

Although we have collected and processed a substantial amount of data, there are still some limitations to consider:

- Sensor.Community uses low-cost sensors, so its measurements should not be treated as directly equivalent to official EEA reference measurements.
- Some sensors have incomplete coverage during November.
- The minimum requirement of six readings per hour is a quality rule selected for this project, not an official Sensor.Community standard.
- Five sensor locations are approximate rather than exact.
- The geographical coordinates of the relevant EEA monitoring station still need to be verified.
- Further calibration and validation would help improve confidence in the sensor measurements.

These limitations will be considered during the next stages of the project and when interpreting the analysis results.

## 9. Prepared data files

The following processed files have been created for further use in the project:

**Sensor.Community data**
- `sensor_community_riga_november_2026.csv` — combined November measurements.
- `sensor_community_hourly_november_2026.csv` — hourly averages for each sensor.
- `sensor_community_hourly_november_2026_complete.csv` — complete hourly timeline, including missing hours.
- `sensor_community_hourly_quality_summary.csv` — summary of hourly data quality.
- `sensor_community_missing_hours_audit.csv` — details of missing hourly records.
- `sensor_coordinates.csv` — sensor IDs, coordinates and location accuracy information.
- `sensor_community_monthly_download_failures.csv` — download failure log, now empty after the successful retries.

**EEA data**
- `riga_pm25_daily_clean.csv` — cleaned daily measurements.
- `riga_pm25_hourly_clean.csv` — cleaned hourly measurements.
- `riga_pm25_cleaning_summary.csv` — summary of the EEA cleaning process.

## 10. Conclusion

Through this work, we have collected, inspected and prepared PM2.5 data from both the EEA and Sensor.Community. We developed Python scripts to automate the downloads, analyse the measurements, identify data-quality issues, calculate hourly averages and check missing data.

We also prepared geographical information about the Sensor.Community monitoring locations and documented the accuracy limitations.

The main data preparation pipeline is now in place, and the processed datasets are ready to be used in the next stage of the Clean Air Graph project, where they will be integrated into the Neo4j graph database for further analysis.