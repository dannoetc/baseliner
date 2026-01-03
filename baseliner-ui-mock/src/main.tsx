import React from 'react'
import ReactDOM from 'react-dom/client'

import '@mantine/core/styles.css';
import './styles/global.css';

import { MantineProvider } from '@mantine/core';
import { theme } from './theme';

import { RouterProvider } from 'react-router-dom';
import { router } from './router';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <MantineProvider theme={theme} defaultColorScheme='light'>
      <RouterProvider router={router} />
    </MantineProvider>
  </React.StrictMode>
);