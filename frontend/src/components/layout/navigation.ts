export interface NavItem {
  to: string
  label: string
  /** Shown as a small "Soon" tag when the feature has no backend yet. */
  soon?: boolean
  icon: string
}

// Icons are inline SVG path data (24x24 outline), so no icon package or network request is needed
export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: 'M3 12l9-9 9 9M5 10v10h5v-6h4v6h5V10' },
  { to: '/analytics', label: 'Analytics', icon: 'M4 20V10m6 10V4m6 16v-7m4 7H2' },
  {
    to: '/upload',
    label: 'Data upload',
    icon: 'M12 16V4m0 0l-4 4m4-4l4 4M4 16v4h16v-4',
  },
  {
    to: '/assistant',
    label: 'AI assistant',
    icon: 'M21 12a8 8 0 01-11.8 7L3 21l2-6.2A8 8 0 1121 12z',
  },
  {
    to: '/reports',
    label: 'Reports',
    icon: 'M7 3h8l4 4v14H7zM15 3v4h4M10 12h6m-6 4h6',
  },
  {
    to: '/settings',
    label: 'Settings',
    icon: 'M12 15a3 3 0 100-6 3 3 0 000 6zm7.4-3a7.4 7.4 0 00-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 00-2-1.2L14.5 3h-4l-.4 2.6a7 7 0 00-2 1.2l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 000 2.4l-2 1.6 2 3.4 2.4-1a7 7 0 002 1.2l.4 2.6h4l.4-2.6a7 7 0 002-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z',
  },
]
