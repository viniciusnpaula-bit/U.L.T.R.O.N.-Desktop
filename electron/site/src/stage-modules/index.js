import { graphModule } from './graph-module.js';
import { hardwareModule } from './hardware-module.js';
import { mapModule } from './map-module.js';
import { notesModule } from './notes-module.js';
import { mediaModule } from './media-module.js';

export const STAGE_MODULES = Object.freeze({
  graph: graphModule,
  hardware: hardwareModule,
  map: mapModule,
  notes: notesModule,
  media: mediaModule,
});

export function getStageModule(kind) {
  return Object.hasOwn(STAGE_MODULES, kind) ? STAGE_MODULES[kind] : null;
}

export function listStageModules() {
  return Object.values(STAGE_MODULES);
}
