// Prints the module pattern for sample inputs, for scripts/check_barcodes.py to scan.
import { widths } from '../src/barcode.js'

const samples = ['IT-000123', '5CG1234XYZ', 'Latitude 7450', 'MacBook Pro 14"', '123456', '12345', '1', '99', '0042',
  'A1234567B', 'X12345678', '1234567890123', 'SN 00 11', 'abc-def_GHI', '~!@#$%^&*()_+{}|:<>?', '90HV0016US', 'C02XL0GHJGH5',
  'PF3ABCDE', 'ThinkPad T14 Gen 5', 'OptiPlex 7020']
console.log(JSON.stringify(samples.map(text => ({ text, widths: widths(text) }))))
