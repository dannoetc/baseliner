import DashboardPage from './pages/DashboardPage';
import { MantineProvider } from '@mantine/core';
import { theme } from './theme';

export default function App () {
  return (
    <MantineProvider theme={theme} defaultColorScheme="dark">
      <DashboardPage />
    </MantineProvider>
  );
}