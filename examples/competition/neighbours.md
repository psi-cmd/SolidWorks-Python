# Gearbox design check

## Findings


## Accepted

- 08_seal_ring-1: not held in group frame: axial- - sealed against the mounting (washer tub), not part of this assembly
- 11_internal_gear_z64-1: not held in group frame: axial- (captured by 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4, touching) - lies on the housing floor; the planet stage stops it lifting
- 13_sun_gear_z24-1: not held in group input: axial- (captured by 09_planet_gear_z20-2, gap 0.90 mm) - spur teeth: no axial load; the planet collars keep it on the shaft

## Contacts between groups

| groups | parts | kind | ok |
| --- | --- | --- | --- |
| frame / planet 2 | 11_internal_gear_z64-1 / 09_planet_gear_z20-2 | thrust | yes |
| frame / planet 2 | 11_internal_gear_z64-1 / 09_planet_gear_z20-2 | line | yes |
| planet 4 / carrier | 09_planet_gear_z20-4 / 03_planet_carrier-1 | thrust | yes |
| frame / carrier | 06_oil_seal-1 / 05_output_shaft-1 | journal | yes |
| carrier / frame | 05_output_shaft-1 / 04_bushing-4 | journal | yes |
| input / frame | 14_input_shaft-1 / 04_bushing-1 | journal | yes |
| input / frame | 07_circlip_12-1 / 04_bushing-1 | thrust | yes |
| carrier / frame | 07_circlip_12-4 / 04_bushing-4 | thrust | yes |
| planet 2 / carrier | 09_planet_gear_z20-2 / 10_planet_shaft-2 | journal | yes |
| frame / planet 1 | 11_internal_gear_z64-1 / 09_planet_gear_z20-1 | thrust | yes |
| frame / planet 1 | 11_internal_gear_z64-1 / 09_planet_gear_z20-1 | line | yes |
| carrier / planet 3 | 10_planet_shaft-3 / 09_planet_gear_z20-3 | journal | yes |
| frame / planet 3 | 11_internal_gear_z64-1 / 09_planet_gear_z20-3 | thrust | yes |
| frame / planet 3 | 11_internal_gear_z64-1 / 09_planet_gear_z20-3 | line | yes |
| carrier / planet 1 | 10_planet_shaft-1 / 09_planet_gear_z20-1 | journal | yes |
| carrier / planet 2 | 03_planet_carrier-1 / 09_planet_gear_z20-2 | thrust | yes |
| carrier / planet 1 | 03_planet_carrier-1 / 09_planet_gear_z20-1 | thrust | yes |
| carrier / planet 3 | 03_planet_carrier-1 / 09_planet_gear_z20-3 | thrust | yes |
| carrier / planet 4 | 10_planet_shaft-4 / 09_planet_gear_z20-4 | journal | yes |
| input / frame | 14_input_shaft-1 / 04_bushing-2 | journal | yes |
| carrier / frame | 05_output_shaft-1 / 04_bushing-3 | journal | yes |
| input / planet 3 | 13_sun_gear_z24-1 / 09_planet_gear_z20-3 | line | yes |
| input / planet 1 | 13_sun_gear_z24-1 / 09_planet_gear_z20-1 | line | yes |
| input / planet 2 | 13_sun_gear_z24-1 / 09_planet_gear_z20-2 | line | yes |
| frame / planet 4 | 11_internal_gear_z64-1 / 09_planet_gear_z20-4 | thrust | yes |
| frame / planet 4 | 11_internal_gear_z64-1 / 09_planet_gear_z20-4 | line | yes |
| input / planet 4 | 13_sun_gear_z24-1 / 09_planet_gear_z20-4 | line | yes |

## Moving groups against the others

| group | axial - | axial + | radial | turning held by |
| --- | --- | --- | --- | --- |
| input | float 0.20 to 04_bushing-2 | 04_bushing-1 | 04_bushing-1, 04_bushing-2 | 09_planet_gear_z20-1 (line), 09_planet_gear_z20-2 (line), 09_planet_gear_z20-3 (line), 09_planet_gear_z20-4 (line) |
| carrier | float 0.20 to 04_bushing-3 | 04_bushing-4, 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4 | 09_planet_gear_z20-1 (journal), 09_planet_gear_z20-2 (journal), 09_planet_gear_z20-3 (journal), 09_planet_gear_z20-4 (journal) |
| planet 4 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-4 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 3 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-3 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 2 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-2 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 1 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-1 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |

## Parts in their group

| part | axial - | axial + | radial | turning held by |
| --- | --- | --- | --- | --- |
| 02_upper_cover-1 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 08_seal_ring-1, 18_screw_ST3_5x12-1, 18_screw_ST3_5x12-2, 18_screw_ST3_5x12-3, 18_screw_ST3_5x12-4 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, housing-1 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 08_seal_ring-1, housing-1 | 04_bushing-3 (fit), 04_bushing-4 (fit), 06_oil_seal-1 (fit), housing-1 (pin) |
| 04_bushing-1 | housing-1 | housing-1 | housing-1 | housing-1 (fit) |
| 04_bushing-2 | housing-1 | housing-1 | housing-1 | housing-1 (fit) |
| 04_bushing-3 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 04_bushing-4 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 05_output_shaft-1 | 07_circlip_12-3 | 07_circlip_12-4 | 03_planet_carrier-1, 07_circlip_12-3, 07_circlip_12-4 | 03_planet_carrier-1 (flat) |
| 06_oil_seal-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 07_circlip_12-1 | 13_sun_gear_z24-1, 14_input_shaft-1 | float 0.10 to 14_input_shaft-1 | 14_input_shaft-1 | - |
| 07_circlip_12-2 | float 0.10 to 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 | - |
| 07_circlip_12-3 | float 0.10 to 05_output_shaft-1 | 05_output_shaft-1 | 05_output_shaft-1 | - |
| 07_circlip_12-4 | 05_output_shaft-1 | float 0.10 to 05_output_shaft-1 | 05_output_shaft-1 | - |
| 08_seal_ring-1 | free | 02_upper_cover-1 | 02_upper_cover-1 | - |
| 10_planet_shaft-1 | 03_planet_carrier-1 | float 0.50 to 12_carrier_support-1 | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-2 | 03_planet_carrier-1 | float 0.50 to 12_carrier_support-1 | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-3 | 03_planet_carrier-1 | float 0.50 to 12_carrier_support-1 | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-4 | 03_planet_carrier-1 | float 0.50 to 12_carrier_support-1 | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 11_internal_gear_z64-1 | captured by 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4, touching | housing-1 | housing-1 | housing-1 (flat/line) |
| 12_carrier_support-1 | 03_planet_carrier-1 | 03_planet_carrier-1 | 03_planet_carrier-1, 10_planet_shaft-1, 10_planet_shaft-2, 10_planet_shaft-3, 10_planet_shaft-4 | 03_planet_carrier-1 (joined/pin), 10_planet_shaft-1 (pin), 10_planet_shaft-2 (pin), 10_planet_shaft-3 (pin), 10_planet_shaft-4 (pin) |
| 13_sun_gear_z24-1 | captured by 09_planet_gear_z20-2, gap 0.90 mm | 07_circlip_12-1, 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 (flat) |
| 15_pulley-1 | 14_input_shaft-1 | 16_washer_8-1 | 14_input_shaft-1 | 14_input_shaft-1 (flat) |
| 16_washer_8-1 | 15_pulley-1 | 17_nut_M8-1 | clamped | clamped |
| 17_nut_M8-1 | 14_input_shaft-1, 16_washer_8-1 | 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 (fit) |
| 18_screw_ST3_5x12-1 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-2 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-3 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-4 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |

## Driving the carrier

Carrier turned 2.000 degrees; mate errors: none; back in place to 0.000000 mm.

| group | turn per carrier turn | rigid (mm) | off axis (mm) |
| --- | --- | --- | --- |
| frame | fixed, moved 0.000000 | | |
| input | 3.6667 | 0.000000 | 0.000000 |
| carrier | 1.0000 | 0.000000 | 0.000000 |
| planet 4 | -3.2000 | 0.000000 | 0.000000 |
| planet 3 | -3.2000 | 0.000000 | 0.000000 |
| planet 2 | -3.2000 | 0.000000 | 0.000000 |
| planet 1 | -3.2000 | 0.000000 | 0.000000 |

