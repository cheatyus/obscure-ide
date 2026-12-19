import {createRoot} from 'react-dom/client';
import {App} from './App';
import './style.css';
import {applyPreferences,defaults} from './prefs';
import {applyTheme} from './theme';
applyTheme(null);
applyPreferences(defaults);
createRoot(document.getElementById('root')!).render(<App/>);
