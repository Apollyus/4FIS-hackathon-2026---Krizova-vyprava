// Nastavení Mantine podle design.md. Barvy samotné žijí v CSS proměnných (theme.css).
import { createTheme, type CSSVariablesResolver } from '@mantine/core'

const FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, sans-serif'
const fieldLabel = { classNames: { label: 'field-label' } }

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: 5,
  autoContrast: true,
  colors: {
    brand: ['#e8f5fd', '#d0eafa', '#a3d5f4', '#6bbbe9', '#2d9bd6', '#0277bd', '#01669f', '#015884', '#014a70', '#013a58'],
  },
  fontFamily: FONT,
  headings: { fontFamily: FONT, fontWeight: '600' },
  radius: { xs: '4px', sm: '6px', md: '8px', lg: '8px', xl: '12px' },
  defaultRadius: 'sm',
  cursorType: 'pointer',
  components: {
    Button: { defaultProps: { radius: 'md' } },
    TextInput: fieldLabel,
    Textarea: fieldLabel,
    Select: fieldLabel,
    NumberInput: fieldLabel,
  },
})

const shared = {
  '--mantine-color-body': 'var(--bg-card)',
  '--mantine-color-text': 'var(--text-primary)',
  '--mantine-color-dimmed': 'var(--text-tertiary)',
  '--mantine-color-default': 'var(--bg-card)',
  '--mantine-color-default-hover': 'var(--bg-card-hover)',
  '--mantine-color-default-border': 'var(--border-subtle)',
}

export const cssVariables: CSSVariablesResolver = () => ({ variables: {}, light: shared, dark: shared })
