import React from 'react';

export default class ChangeDetectionErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Unexpected error in Change Detection.' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="card" style={{ padding: '20px', margin: '16px 0' }}>
          <h2 className="card-title">Change Detection Unavailable</h2>
          <p style={{ color: 'var(--color-text-secondary)', marginBottom: '12px' }}>
            {this.state.message}
          </p>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => this.setState({ hasError: false, message: '' })}
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
