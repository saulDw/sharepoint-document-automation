import { BaseClientSideWebPart } from '@microsoft/sp-webpart-base';
import { ODataVersion, SPHttpClient } from '@microsoft/sp-http';

import { mount } from '../../app/app';

/** Thin host for the app, which is built from ../src by `npm run build:sharepoint`. */
export default class InterventiesWebPart extends BaseClientSideWebPart<object> {
  private _unmount: (() => void) | undefined;

  public render(): void {
    // SharePoint calls this again on page changes; keep what the user typed.
    if (this._unmount) return;

    const { spHttpClient, pageContext } = this.context;
    const configuration = SPHttpClient.configurations.v1.overrideWith({ defaultODataVersion: ODataVersion.v3 });
    this._unmount = mount(this.domElement, {
      webUrl: pageContext.web.absoluteUrl,
      send: ({ url, method, headers, body }) => spHttpClient.fetch(url, configuration, { method, headers, body })
    });
  }

  protected onDispose(): void {
    this._unmount?.();
    this._unmount = undefined;
  }
}
