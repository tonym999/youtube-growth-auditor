# YouTube Channel Growth Auditor

A command-line tool that analyzes a YouTube channel's publicly available metrics to determine whether its growth appears organic or suspicious.

## Features

- **Views-to-subscriber ratio analysis** - Detects subscriber counts that don't match viewership
- **Engagement metrics** - Analyzes like and comment ratios
- **View count volatility** - Identifies suspicious spikes in specific videos
- **Dead video detection** - Finds patterns where few videos inflate averages
- **Engagement consistency** - Measures how consistently the audience engages
- **Channel handle support** - Use `@username` instead of channel IDs
- **Colored terminal output** - Easy-to-read severity indicators
- **JSON export** - Export full reports for further analysis
- **Quiet mode** - Script-friendly output for automation

## Setup

### 1. Install Dependencies

```bash
cd tools/youtube-auditor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Get a YouTube Data API Key

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or select an existing one)
3. Navigate to **APIs & Services** > **Library**
4. Search for and enable **YouTube Data API v3**
5. Go to **APIs & Services** > **Credentials**
6. Click **Create Credentials** > **API Key**
7. Copy your API key

### 3. Set Your API Key

Either pass it directly:

```bash
python youtube_growth_auditor.py --channel @MrBeast --api-key YOUR_API_KEY
```

Or set an environment variable:

```bash
export YOUTUBE_API_KEY=YOUR_API_KEY
python youtube_growth_auditor.py --channel @MrBeast
```

## Usage

### Basic Usage

```bash
# By channel handle (recommended)
python youtube_growth_auditor.py --channel @MrBeast

# By channel ID
python youtube_growth_auditor.py --channel-id UCX6OQ3DkcsbYNE6H8uQQuVA
```

### Finding a Channel ID

- Look at the channel URL: `youtube.com/channel/UCxxxxxx`
- Or use the `--channel @handle` option (the tool resolves it automatically)

### Advanced Options

```bash
# Analyze more videos (default is 50)
python youtube_growth_auditor.py --channel @MrBeast --max-videos 100

# Export results to JSON
python youtube_growth_auditor.py --channel @MrBeast --export-json report.json

# Quiet mode (only outputs verdict, useful for scripts)
python youtube_growth_auditor.py --channel @MrBeast --export-json report.json --quiet

# Combine options
python youtube_growth_auditor.py --channel @MrBeast --max-videos 100 --export-json detailed_report.json
```

## Understanding the Report

### Key Metrics

| Metric | Description | Healthy Range |
|--------|-------------|---------------|
| Views-to-subscriber % | Average views per video / total subscribers | 2-10%+ |
| Engagement rate | (likes + comments) / views | 2-8%+ |
| Like-to-view ratio | likes / views | 1-5%+ |
| Comment-to-view ratio | comments / views | 0.05%+ |
| View count volatility (CV) | Coefficient of variation in views | < 3.0 |

### Red Flag Severity Levels

- **HIGH** (!!!): Strong indicators of inorganic activity
- **MEDIUM** (!!): Concerning patterns worth investigating
- **LOW** (!): Minor anomalies, may be explainable

### Verdict Categories

- **LIKELY ORGANIC** - No red flags detected
- **MOSTLY CLEAN** - Minor concerns but nothing definitive
- **SLIGHTLY SUSPICIOUS** - Minor anomalies worth investigating
- **QUESTIONABLE** - Some concerning patterns detected
- **SUSPICIOUS** - Multiple strong indicators of inorganic growth

## API Quota

The YouTube Data API has a free quota of **10,000 units per day**.

Approximate costs per audit:
- Channel info: 1 unit
- 50 video IDs: ~3 units
- 50 video details: ~3 units
- Handle resolution (if used): ~100 units

You can safely run **50-100 audits per day** with the free tier.

## Limitations

- **No historical data**: The API only provides current metrics, not subscriber count history
- **Hidden metrics**: Some channels hide subscriber counts or disable comments
- **Shorts impact**: YouTube Shorts may skew engagement metrics
- **No subscriber timeline**: Cannot detect sudden subscriber spikes directly

For deeper analysis, cross-reference results with [SocialBlade](https://socialblade.com/) subscriber history charts.

## Example Output

```
========================================================================
  YOUTUBE CHANNEL GROWTH AUDIT REPORT
========================================================================

  Channel:       Example Channel
  Channel ID:    UCxxxxxxxxxxxxxxxxxx
  Created:       2020-01-15
  Subscribers:   500,000
  Total Views:   50,000,000
  Total Videos:  200
  Analysed:      50 most recent videos

────────────────────────────────────────────────────────────────────────
  KEY METRICS
────────────────────────────────────────────────────────────────────────

  Avg views/video:               150,000
  Views-to-subscriber %:          30.00%
  Avg engagement rate:             4.500%
  Avg like-to-view ratio:          4.000%
  Avg comment-to-view %:          0.5000%
  View count volatility:            1.20 (CV)

────────────────────────────────────────────────────────────────────────
  RED FLAGS
────────────────────────────────────────────────────────────────────────

  [OK] No red flags detected.

────────────────────────────────────────────────────────────────────────
  VERDICT: LIKELY ORGANIC - No red flags detected in available data
────────────────────────────────────────────────────────────────────────
```

## License

MIT
