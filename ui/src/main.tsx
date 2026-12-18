import {createRoot} from 'react-dom/client';
import {App} from './App';
import './style.css';
import {applyTheme} from './theme';
applyTheme(null);
createRoot(document.getElementById('root')!).render(<App/>);
