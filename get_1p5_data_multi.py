# IMPORTANT: The script in its current form will only download from H2000 or the nearest time folder if H2000 doesn't exist.
# If H2000 exists, but the specified wavelength isn't in the folder, it will not go looking in other time files. This functionality
# would need to be added.

import os
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import time
from concurrent.futures import ThreadPoolExecutor
import requests

# BASE_DOWNLOAD_PATH = '/Volumes/X9Pro/'
FOLDER_LINKS = 0
DATA_LINKS = 1
#H2000
# TARGET_TIME = 2000

# returns True if specified folder name is within specified year range (inclusive)
def is_desired_year_folder(start_year, end_year, folder_name):
    try:
        folder_name_as_num = int(folder_name[:-1])
        if folder_name_as_num >= start_year and folder_name_as_num <= end_year:
            return True
        else:
            return False
    except ValueError:
        return False

# returns a list of file directory links if file_bool equals FOLDER_LINKS else returns list of file links if file_bool equals DATA_LINKS
def get_links_from_url(url, file_bool):
    # Make a request to get the HTML content of the main page
    response = requests.get(url, timeout=120)
    response.raise_for_status()  # Ensure we notice bad responses

    # Parse the HTML content using BeautifulSoup
    soup = BeautifulSoup(response.text, 'html.parser')

    # Find all directory links on current page. These will have text "YYYYMM/" ignore the link to the Parent Directory
    if file_bool:
        return soup.find_all('a', href=lambda href: href and href.endswith('.fits'))
    #return soup.find_all('a', href=lambda href: href and href.endswith('/'), string=lambda text: text != "Parent Directory")
    return soup.find_all('a', href=lambda href: href and href.endswith('/') and href != '../')

def download_file(url, filename):
    """Download a file from a URL and save it to a local file."""
    #print(f"Starting download: {url}")
    response = requests.get(url, timeout=120)
    response.raise_for_status()  # Ensure the request was successful

    with open(filename, 'wb') as f:
        f.write(response.content)
    print(f"Downloaded {filename}")

def download_files(urls, download_dir):
    with ThreadPoolExecutor() as executor:
        futures = []
        for url in urls:
            #print(f"URL: {url}")
            #print(f"splat: {url.split("/")[]}")
            # make the download directory if it doesn't already exist
            download_directory = os.path.join(download_dir, url.split("/")[-5], url.split("/")[-1][-8:-5])
            os.makedirs(download_directory, exist_ok=True)
            download_file_path = os.path.join(download_directory, url.split("/")[-1]) 
            # Schedule the download_file function to be executed
            futures.append(executor.submit(download_file, url, download_file_path))

        # Wait for all futures to complete
        for future in futures:
            future.result()  # This will re-raise any exceptions caught during the execution

def get_time_distance(time_str1, time_str2):
    """
    Calculates the absolute time difference between two time strings in HHMM format.

    Args:
        time_str1 (str): The first time string in HHMM format (e.g., "0930").
        time_str2 (str): The second time string in HHMM format (e.g., "1415").

    Returns:
        integer: An integer representing the absolute difference between the two times in minutes
    """
    hours_t1 = int(time_str1[:2])
    minutes_t1 = int(time_str1[2:])
    total_mins_t1 = hours_t1 * 60 + minutes_t1

    hours_t2 = int(time_str2[:2])
    minutes_t2 = int(time_str2[2:])
    total_mins_t2 = hours_t2 * 60 + minutes_t2

    return abs(total_mins_t1 - total_mins_t2)

def main():
    # Define desired wavelengths:
    #desired_wavelengths = ['0094', '0131', '0171', '0193', '0211', '0304', '0335', '1600', '4500']
    desired_wavelengths = ['0094', '0171', '0193', '0304']
    time_window = ["H1200/", "H1300/", "H1400/", "H1500/", "H1600/", "H1700/", "H1800/", "H1900/", "H2000/", "H2100/", "H2200/", "H2300/"]

    # Define the base URL of the website directory
    base_url = "https://jsoc1.stanford.edu/data/aia/synoptic/"
    monthly_file_urls = []
    i = 0

    # Where to download: 
    download_dir = "/media/faraday/DATA/solar/SDO/AIA/LVL1.5/all"
    
    year_links = get_links_from_url(base_url, FOLDER_LINKS)
    start_time = time.time()

    # Loop through each YYYY/ link and follow down to fits files
    for year_link in year_links:
        print(year_link['href'])

        if not is_desired_year_folder(2022,2025, year_link['href']):
            continue
        # append YYYY/ to the base url
        year_url = urljoin(base_url, year_link['href'])
        # get month links from year_url
        year_month_links = get_links_from_url(year_url, FOLDER_LINKS)
        
        # Loop through each month link for the given YYYY/ subdirectory
        for month_link in year_month_links:
            print("   {}".format(month_link['href']))
            if year_link['href'] == "2022/" and int(month_link['href'][:-1]) < 4:
                continue
            year_month_url = urljoin(year_url, month_link['href'])
            year_month_links = get_links_from_url(year_month_url, FOLDER_LINKS)
        
            # Loop through each day-link in the YYYY/MM/ subdirectory
            for day_link in year_month_links:
                closest_file_dict = {wl:None for wl in desired_wavelengths}
                print("      {}".format(day_link['href']))
                year_month_day_url = urljoin(year_month_url, day_link['href'])
                available_time_folders = [time_link['href'] for time_link in get_links_from_url(year_month_day_url, FOLDER_LINKS)]

                for hour_folder in time_window:
                    if hour_folder in available_time_folders:
                        year_month_day_time_url = urljoin(year_month_day_url, hour_folder)
                        year_month_day_hour_links = get_links_from_url(year_month_day_time_url, DATA_LINKS)
                        for filename in year_month_day_hour_links:
                            curr_filename_wl = filename['href'].split('_')[-1][:4]
                            curr_filename_time = filename['href'].split('_')[1]
                            if curr_filename_wl in desired_wavelengths:
                                if (closest_file_dict[curr_filename_wl] == None or (get_time_distance(curr_filename_time, "1952") < get_time_distance(closest_file_dict[curr_filename_wl].split("_")[-2], "1952"))):
                                    closest_file_dict[curr_filename_wl] = urljoin(year_month_day_time_url, filename['href'])

                    #print(year_month_day_time_links)
                # else:
                #     print(f"H2000/ not available for {day_link['href']}")

                if None not in closest_file_dict.values():
                    #print(list(closest_file_dict.values()))
                    print(closest_file_dict)
                    download_files(closest_file_dict.values(), download_dir)

            #     #select the time section closest to H2000
            #     time_folders = [x['href'] for x in year_month_day_time_links]
            #     #print(time_folders)
            #     closest_time_folder_to_H2000 = min(time_folders, key=lambda x: abs(int(x[1:-1]) - TARGET_TIME))
            #     print(f"Time folder closest to H2000: {closest_time_folder_to_H2000}")
            #     year_month_day_time_url = urljoin(year_month_day_url, closest_time_folder_to_H2000)
            #     data_files_links = get_links_from_url(year_month_day_time_url, DATA_LINKS)
                
            #     if len(data_files_links) == 0:
            #         continue

            #     time_differences=[]
            #     for file in data_files_links:
            #         parts = file['href'].split('_')
            #         try:
            #             time_part = int(parts[1])  # Assuming the time part is always the second segment
            #             time_difference = abs(time_part - TARGET_TIME)
            #             time_differences.append((time_difference, file))
            #         except (ValueError, IndexError):
            #             # Skip files that don't conform to the expected format
            #             continue

            #         # If no files are processed, handle this case
            #         if not time_differences:
            #             print("No files processed or files did not meet expected format")
            #         else:
            #             # Determine the minimum time difference
            #             min_difference = min(time_differences, key=lambda x: x[0])[0]

            #         # Collect all files that have this minimum difference
            #         closest_time_files = [file for diff, file in time_differences if diff == min_difference]
            #         file_links = [x for x in closest_time_files if x['href'].split('_')[-1][:-5] in ['0094', '0131', '0171', '0193', '0211', '0304']]
            #     for file in file_links:
            #         print("         {}".format(file['href']))
            #     curr_day_file_urls = [urljoin(year_month_day_time_url, x['href']) for x in file_links]
            #     monthly_file_urls += curr_day_file_urls
            # print(f"Number of files to download this month: {len(monthly_file_urls)}")
            # download_files(monthly_file_urls, BASE_DOWNLOAD_PATH + "aia_1.5_data/")
            # monthly_file_urls = []

                #file_url = urljoin(year_month_day_time_url, closest_file)
                #file_urls.append(file_url)
                        
                
        """
        links_with_diff = []
        for link in year_month_day_time_links:
            time_part = int(link['href'].split('_')[1])  # Assuming the time part is always correctly formatted as the second segment
            filter_code = link['href'].split('_')[-1][:-5]  # Assuming the filter code is before the last 5 characters (e.g., ".fits")
            if filter_code in ['0094', '0131', '0171', '0193', '0211', '0304']:
                time_difference = abs(time_part - TARGET_TIME)
                links_with_diff.append((time_difference, link['href']))

        # Now, find the link with the smallest time difference
        if links_with_diff:  # Ensure the list is not empty to avoid ValueError in min()
            _, closest_link = min(links_with_diff, key=lambda x: x[0])
        else:
            closest_link = None

        print(closest_link)
        



        
        file_links = [
            x['href'] for x in year_month_day_time_links
            if x['href'].split('_')[1] == "2000" and
            x['href'].split('_')[-1][:-5] in ['0094', '0131', '0171', '0193', '0211', '0304'
                                                ]]                
        print(len(file_links))
        #print(year_month_day_time_links[0].split('_'))
        #file_links = [x['href'] for x in year_month_day_time_links if x.split('_')[1] == "2000"]

        #print(file_links)
        #print("here")
        #if there are no files in the folder, continue
        #if len(file_links) == 0:
        #    continue
        #print("choosing closest file")

        #choose the image with the closest proximity to 8pm (H200000)
        #closest_file = min(file_links, key=lambda x: abs(int(x.split('_')[1]) - TARGET_TIME))
        file_url = urljoin(year_month_day_wl_url, closest_file)
        #file_urls.append(file_url)

#download_files(file_urls, BASE_DOWNLOAD_PATH + "stereo_data/")
#file_urls = []
            """

if __name__ == "__main__":
    main()
