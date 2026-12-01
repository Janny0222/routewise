/** IANA time zones the browser knows, with the Philippines first for the default market. */
export function timeZoneOptions(): string[] {
  const all =
    typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []
  const rest = all.filter((z) => z !== 'Asia/Manila')
  return ['Asia/Manila', ...rest]
}

export const currencyOptions = [
  { code: 'PHP', label: 'PHP — Philippine peso' },
  { code: 'USD', label: 'USD — US dollar' },
  { code: 'SGD', label: 'SGD — Singapore dollar' },
  { code: 'IDR', label: 'IDR — Indonesian rupiah' },
  { code: 'MYR', label: 'MYR — Malaysian ringgit' },
  { code: 'VND', label: 'VND — Vietnamese dong' },
  { code: 'THB', label: 'THB — Thai baht' },
  { code: 'EUR', label: 'EUR — Euro' },
] as const
