import os
import base64
import re
from bs4 import BeautifulSoup

html_file = 'datalab-output-The_Third_Reich_in_Power_-_Richard_J_Evans.pdf.html'
output_html = 'datalab-output-The_Third_Reich_in_Power_-_Richard_J_Evans.pdf.extracted.html'
image_dir = 'images'

if not os.path.exists(image_dir):
    os.makedirs(image_dir)

print(f"Loading {html_file}...")
with open(html_file, 'r', encoding='utf-8') as f:
    soup = BeautifulSoup(f, 'html.parser')

images = soup.find_all('img')
count = 0

print("Extracting images...")
for img in images:
    src = img.get('src')
    if src and src.startswith('data:image'):
        # Match data:image/ext;base64,data
        match = re.match(r'data:image/([^;]+);base64,(.*)', src)
        if match:
            ext = match.group(1)
            data = match.group(2)
            
            # Standardize extension
            if ext == 'jpeg':
                ext = 'jpg'
            
            count += 1
            image_filename = f'image_{count}.{ext}'
            image_path = os.path.join(image_dir, image_filename)
            
            try:
                # Pad base64 if necessary
                missing_padding = len(data) % 4
                if missing_padding:
                    data += '=' * (4 - missing_padding)
                
                with open(image_path, 'wb') as img_f:
                    img_f.write(base64.b64decode(data))
                
                # Update src to relative path
                img['src'] = image_path
            except Exception as e:
                print(f"Error extracting image {count}: {e}")

print(f"Saving updated HTML to {output_html}...")
with open(output_html, 'w', encoding='utf-8') as f:
    f.write(str(soup))

print(f"Successfully extracted {count} images.")
