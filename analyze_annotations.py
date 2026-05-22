import json

with open('annotations.json', 'r') as f:
    data = json.load(f)

annotations = data['annotations']
highlights = [a for a in annotations if a['type'] == 'kindle.highlight']
notes = [a for a in annotations if a['type'] == 'kindle.note']

highlight_map = {h['start']: h for h in highlights}

matched = 0
for note in notes:
    if note['start'] in highlight_map:
        matched += 1
    elif any(h['start'] <= note['start'] <= h['end'] for h in highlights):
        matched += 1

print(f"Total highlights: {len(highlights)}")
print(f"Total notes: {len(notes)}")
print(f"Matched notes: {matched}")
