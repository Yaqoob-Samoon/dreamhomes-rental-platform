import { Component } from 'react';

export default class RouteBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <div role="alert" className="dh-panel mx-auto my-10 max-w-lg space-y-4 p-6 text-center">
          <h1 className="text-xl font-semibold text-ink-900">Unable to open this page</h1>
          <p className="text-sm text-ink-600">Reload the page to try again. Your previous actions will not be retried automatically.</p>
          <button type="button" className="dh-primary" onClick={() => window.location.reload()}>Reload page</button>
        </div>
      );
    }
    return this.props.children;
  }
}
