# FILE: tradepanel/patterns.py
import pandas as pd
# import tkinter as tk # REMOVE THIS - PatternAnalyzer should not depend on Tkinter
from typing import List, Dict, Any, Optional # Added Optional
import logging # Added logging

logger = logging.getLogger(__name__) # Added logger

class PatternAnalyzer:
    """Analyzes historical trade data snapshots to detect patterns."""

    # --- MODIFIED __init__ ---
    def __init__(self, threshold_config: Optional[Dict[str, Any]] = None) -> None:
        """
        Initializes the PatternAnalyzer.
        Args:
            threshold_config: A dictionary of thresholds for pattern detection.
                              Expected keys might include 'return_std_dev', 
                              'consecutive_wins', 'volume_spike', etc.
        """
        self.historical_data: pd.DataFrame = pd.DataFrame()
        
        # Default thresholds
        default_thresholds: Dict[str, float] = {
            'return_std_dev': 2.0,
            'consecutive_wins': 3.0,
            'volume_spike': 1.5,
            'high_volatility': 0.1
            # Add any other default thresholds your patterns use
        }

        # Override defaults with provided config
        self.pattern_thresholds: Dict[str, float] = default_thresholds.copy() # Start with defaults
        if threshold_config:
            for key, value in threshold_config.items():
                if key in self.pattern_thresholds:
                    try:
                        self.pattern_thresholds[key] = float(value)
                    except ValueError:
                        logger.warning(f"Could not convert threshold '{key}' value '{value}' to float. Using default.")
                else:
                    # If you want to allow arbitrary thresholds from config:
                    # try:
                    #    self.pattern_thresholds[key] = float(value)
                    # except ValueError:
                    #    logger.warning(f"Could not convert new threshold '{key}' value '{value}' to float.")
                    logger.warning(f"Unknown threshold '{key}' in threshold_config. Ignoring.")
        
        logger.info(f"PatternAnalyzer initialized with thresholds: {self.pattern_thresholds}")

        # REMOVED Tkinter variables - these should not be here.
        # self.selected_target_profit: tk.StringVar = tk.StringVar(value="All")
        # self.selected_target_loss: tk.StringVar = tk.StringVar(value="All")

    def add_snapshot(self, snapshot_data: Dict[str, Any]) -> None:
        """Adds a new data snapshot to the historical data.
        Args:
            snapshot_data: A dictionary representing the new snapshot.
        """
        new_row = pd.DataFrame([snapshot_data])
        # Ensure consistent dtypes if historical_data is not empty
        if not self.historical_data.empty:
            for col in new_row.columns:
                if col in self.historical_data.columns:
                    # Attempt to cast new_row's column to historical_data's dtype
                    # This is a simple approach; more robust dtype management might be needed
                    try:
                        if pd.api.types.is_numeric_dtype(self.historical_data[col].dtype):
                            new_row[col] = pd.to_numeric(new_row[col], errors='coerce')
                        # Add other dtype conversions if necessary (e.g., datetime)
                    except Exception as e:
                        logger.warning(f"Could not align dtype for column '{col}' in add_snapshot: {e}")
        
        self.historical_data = pd.concat([self.historical_data, new_row], ignore_index=True)


    # The `detect_patterns` method and its helpers (_detect_trends, etc.)
    # will now use `self.pattern_thresholds` which can be configured from `orchestrator.py`.
    # For example, in _detect_anomalies:
    # `if abs(z_scores.iloc[-1]) > self.pattern_thresholds['return_std_dev']:`
    # This line already correctly uses the instance's pattern_thresholds.

    # Your existing detect_patterns, _detect_trends, _detect_anomalies,
    # _detect_time_patterns, _detect_correlations methods remain the same as you provided.
    # I'll include them for completeness of the class structure if you want to replace the whole class.
    
    def detect_patterns(self) -> List[str]:
        """Detects predefined patterns in the historical data.
        Returns:
            A list of strings describing detected patterns.
        """
        patterns: List[str] = []
        if len(self.historical_data) < 2: # Some patterns might need more data (e.g., trends)
            logger.debug("Insufficient data for pattern detection (less than 2 snapshots).")
            # Return an empty list instead of a message if orchestrator expects patterns or None
            return [] 

        # Filtering based on target_profit/loss should happen *before* data is added to PatternAnalyzer
        # or filter values should be passed to this method if patterns depend on them.
        # For now, assuming detect_patterns works on all `self.historical_data`.

        patterns.extend(self._detect_trends())
        patterns.extend(self._detect_anomalies())
        patterns.extend(self._detect_time_patterns())
        patterns.extend(self._detect_correlations())
        
        if not patterns:
            logger.debug("No specific patterns detected in snapshot history.")
        return patterns


    def _detect_trends(self) -> List[str]:
        """Detects upward or downward trends in key metrics."""
        trends: List[str] = []
        # Example metrics that might be in your snapshot_data
        # Ensure these keys match what's in the dicts passed to add_snapshot
        metrics_to_check = { 
            'Buy_Open_Positive_Trades': 'Buy Open Positive Trades', # Key in data: Display Name
            'Sell_Open_Positive_Trades': 'Sell Open Positive Trades',
            'Latest_Price': 'Latest Price' 
            # Add other numeric metrics you expect in snapshots, e.g., 'Net_Return_Block0'
        }

        for metric_key, display_name in metrics_to_check.items():
            if metric_key in self.historical_data.columns:
                numeric_metric = pd.to_numeric(self.historical_data[metric_key], errors='coerce')
                # Drop NaNs that might result from coercion or non-existent data
                numeric_metric_clean = numeric_metric.dropna()

                if len(numeric_metric_clean) < 4:  # Need at least 3 changes (4 data points) for a trend of 3 periods
                    continue
                
                changes = numeric_metric_clean.pct_change().dropna() # pct_change needs at least 2 points
                if len(changes) < 3:
                    continue

                # Check last 3 changes for sustained trend
                last_three_changes = changes.tail(3)
                if all(change > 0.001 for change in last_three_changes): # Use a small epsilon for "greater than zero"
                    trends.append(f"Sustained upward trend in {display_name}")
                elif all(change < -0.001 for change in last_three_changes): # Use a small epsilon for "less than zero"
                    trends.append(f"Sustained downward trend in {display_name}")
        return trends

    def _detect_anomalies(self) -> List[str]:
        """Detects anomalous values in specified metrics based on Z-score."""
        anomalies: List[str] = []
        # Metrics for Z-score anomaly detection
        # Ensure these keys match what's in the dicts passed to add_snapshot
        metrics_to_check_anomaly = {
            'Latest_Price': 'Latest Price',
            # 'Net_Return_Block0': 'Block 0 Net Return' # Example
        }

        std_dev_threshold = self.pattern_thresholds.get('return_std_dev', 2.0) # Use configured threshold

        for metric_key, display_name in metrics_to_check_anomaly.items():
            if metric_key in self.historical_data.columns:
                metric_values = pd.to_numeric(self.historical_data[metric_key], errors='coerce').dropna()
                if not metric_values.empty and len(metric_values) > 1:
                    std_val = metric_values.std()
                    if std_val > 1e-9: # Avoid division by zero or near-zero std
                        mean_val = metric_values.mean()
                        z_scores = (metric_values - mean_val) / std_val
                        if abs(z_scores.iloc[-1]) > std_dev_threshold:
                            anomalies.append(f"Anomalous {display_name} (Z-score: {z_scores.iloc[-1]:.2f})")
        return anomalies

    def _detect_time_patterns(self) -> List[str]:
        """Placeholder for detecting time-based patterns."""
        return []

    def _detect_correlations(self) -> List[str]:
        """Detects strong correlations between numeric metrics in snapshots."""
        correlations: List[str] = []
        # Consider a predefined list of metrics for correlation rather than all numeric ones
        # to make it more meaningful and less noisy.
        # Ensure these keys match what's in the dicts passed to add_snapshot
        metrics_for_correlation = [
            'Buy_Open_Positive_Trades', 'Sell_Open_Positive_Trades', 
            'Buy_Closed_Positive_Trades', 'Sell_Closed_Positive_Trades',
            'Latest_Price'
            # 'Net_Return_Block0', 'Trade_Volume_Block0' # Examples
        ]
        
        # Filter historical_data to only include these relevant columns and ensure they are numeric
        relevant_df = self.historical_data.copy()
        numeric_cols_to_correlate = []
        for col in metrics_for_correlation:
            if col in relevant_df.columns:
                relevant_df[col] = pd.to_numeric(relevant_df[col], errors='coerce')
                numeric_cols_to_correlate.append(col)
        
        # Drop rows where any of these specific columns are NaN for correlation calculation
        # and then select only these columns.
        df_for_corr = relevant_df[numeric_cols_to_correlate].dropna()


        if len(df_for_corr.columns) > 1 and len(df_for_corr) > 1: # Need at least 2 columns and 2 rows
            try:
                corr_matrix = df_for_corr.corr()
                for i in range(len(corr_matrix.columns)):
                    for j in range(i + 1, len(corr_matrix.columns)):
                        col1 = corr_matrix.columns[i]
                        col2 = corr_matrix.columns[j]
                        val = corr_matrix.loc[col1, col2]
                        if pd.notna(val) and abs(val) > 0.75: # Configurable threshold?
                            correlations.append(f"Strong correlation ({val:.2f}) between {col1} & {col2}")
            except Exception as e:
                logger.error(f"Error calculating correlations: {e}")
        return correlations