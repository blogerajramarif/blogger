# Urdu theme fix

`theme-urdu-fixed.xml` = your Picture Window backup + Jameel Noori Nastaleeq for Urdu post titles, headings and body (added at the end of the skin CSS and before `</body>`).
Font: `fonts/JameelNooriNastaleeq-subset.woff2` (served by jsDelivr only if this repo is public; otherwise the public tariq-abdullah copy is used automatically).

Install: Blogger > Theme > arrow next to Customize > Restore > upload `theme-urdu-fixed.xml`.
Re-create after theme changes: `python theme/urdu_theme_patch.py <backup.xml> theme/theme-urdu-fixed.xml`
