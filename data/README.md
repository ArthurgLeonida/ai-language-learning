# Downloads

Dictionaries, recordings and generated speech, one folder per language. Git ignores all of it except this file. Everything can be downloaded or made again:

```
python tools/packs.py fetch --lang ko
python tools/audio.py words --lang ko
```

Some sources allow private use only, so do not share this folder. `languages/<code>/sources.json` lists each source and its terms.

`azure-use.json` counts this month's use of the free Azure allowance. If you delete it, the count starts at zero, but Azure's own count does not.
