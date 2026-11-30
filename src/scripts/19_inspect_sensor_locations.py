
import requests

sensor_ids = [19119, 40152, 57947, 96368, 98755]

for sensor_id in sensor_ids:
    print(f"\nChecking sensor {sensor_id}...")

    url = f"https://data.sensor.community/airrohr/v1/sensor/{sensor_id}/"

    try:
        response = requests.get(url, timeout=30)
        print("Status:", response.status_code)
        response.raise_for_status()

        data = response.json()

        if data:
            location = data[0].get("location")
            print("Location details:", location)
        else:
            print("No readings returned.")

    except requests.RequestException as error:
        print("Request failed:", error)
