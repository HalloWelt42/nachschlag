import "appkern-oberflaeche/stil.css";
// Vorlage Lesesaal in allen Breiten, fest über data-vorlage in index.html (HELF-537, Entwurf 02)
import "appkern-oberflaeche/vorlage/lesesaal.css";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/700.css";
import "flag-icons/css/flag-icons.min.css";
import "./stil/nachschlag.css";
import { mount } from "svelte";
import App from "./App.svelte";
import { fremdeVerweiseImNeuenTab } from "./lib/fremde-verweise";

mount(App, { target: document.getElementById("app")! });

fremdeVerweiseImNeuenTab();
