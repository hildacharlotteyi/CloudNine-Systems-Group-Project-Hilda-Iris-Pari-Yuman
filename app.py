from flask import Flask, render_template, request, abort
import os
import sqlite3

app = Flask(__name__)

#database connection: connecting to cloudnine database
def get_db_connection():
    conn = sqlite3.connect('cloudnine.db')
    conn.row_factory = sqlite3.Row
    return conn


# Business report names, in the same order as the original SQL queries.
report_names = ['Capacity availability', 'Deployment ownership', 'Payment follow-up',
                'Data center footprint', 'Deployment incidents', 'Revenue breakdown',
                'Service demand', 'Maintenance activity', 'Resource consumption']

report_descriptions = [
    'Review unassigned resources by region as of November 17, 2026. Regions with no free resources are not shown.',
    'See which staff members are responsible for deployments.',
    'Identify clients with no recorded non-refund payment. This is not a list of outstanding balances.',
    'Explore the geographic distribution of data centers.',
    'Review reported failures and hardware repairs during resource assignments.',
    'Compare recorded charges by resource type and share of all charges. Charges are not necessarily collected revenue.',
    'Compare the number of reservation requirements requesting each service.',
    'Compare maintenance event counts by resource type and action.',
    'Review actual consumption by resource type, metric and unit. Different units are not combined.'
]

# Report IDs grouped by business department for the navigation.
sections = [('Infrastructure', [1, 4, 9]), ('Operations', [2, 5, 8]),
            ('Finance', [6, 3]), ('Customer services', [7])]

# Friendly headings for database column names.
column_labels = {
    'regionName': 'Region', 'freeResources': 'Free resources',
    'firstName': 'First name', 'lastName': 'Last name', 'deploymentName': 'Deployment',
    'clientName': 'Client', 'country': 'Country', 'dataCenterName': 'Data center',
    'resourceCode': 'Resource', 'actionType': 'Action', 'timestamp': 'Event time',
    'typeName': 'Resource type', 'intendedUse': 'Intended use',
    'totalRevenue': 'Charges ($)', 'percentOfRevenue': 'Share of charges (%)',
    'serviceName': 'Service', 'numberOfRequests': 'Requests', 'eventCount': 'Events',
    'metricType': 'Metric', 'unit': 'Unit', 'totalActualUsage': 'Actual usage'
}

# 9 completed sql queries from cloudnine_running_queries
queries = [
    """SELECT region.regionName, COUNT (resource.resourceId) AS freeResources
FROM region
JOIN availability_zone ON availability_zone.regionId = region.regionId
JOIN data_center ON availability_zone.availabilityZoneId = data_center.availabilityZoneId
JOIN resource ON resource.dataCenterId = data_center.dataCenterId
WHERE resource.resourceId NOT IN(
    SELECT resourceId FROM resource_assignment
    WHERE '2026-11-17' BETWEEN assignedFROM AND assignedTO
)
GROUP BY region.regionName
ORDER BY region.regionName;""",
    """SELECT staff.firstName, staff.lastName, deployment.deploymentName
FROM staff
JOIN deployment ON deployment.staffId = staff.staffId
ORDER BY staff.firstName;""",
    """SELECT client.clientName
FROM client
WHERE client.clientId NOT IN(
    SELECT billing_account.clientId
    FROM billing_account
    JOIN client_payment_record ON client_payment_record.billingAccountId = billing_account.billingAccountId
    WHERE client_payment_record.paymentType NOT LIKE '%Refund%')
ORDER BY client.clientName;""",
    """SELECT availability_zone.country, data_center.dataCenterName
FROM data_center
JOIN availability_zone
    ON availability_zone.availabilityZoneId=data_center.availabilityZoneId
ORDER BY availability_zone.country;""",
    """SELECT deployment.deploymentName,
       resource.resourceCode,
       resource_maintenance_log.actionType,
       resource_maintenance_log.timestamp
FROM resource_maintenance_log
JOIN resource
  ON resource.resourceId = resource_maintenance_log.resourceId
JOIN resource_assignment
  ON resource_assignment.resourceId = resource_maintenance_log.resourceId
 AND resource_maintenance_log.timestamp
     BETWEEN resource_assignment.assignedFrom AND resource_assignment.assignedTo
JOIN deployment
  ON deployment.deploymentId = resource_assignment.deploymentId
WHERE resource_maintenance_log.actionType IN ('Failure Report', 'Hardware Repair')
ORDER BY resource_maintenance_log.timestamp;""",
    """SELECT resource_type.typeName,
       resource_type.intendedUse,
       ROUND(SUM(charge.amount), 2) AS totalRevenue,
       ROUND(100.0 * SUM(charge.amount) / (SELECT SUM(charge.amount) FROM charge), 1) AS percentOfRevenue
FROM charge
JOIN usage_record
  ON usage_record.usageRecordId= charge.usageRecordId
JOIN resource_assignment
  ON resource_assignment.assignmentId= usage_record.assignmentId
JOIN resource
  ON resource.resourceId =resource_assignment.resourceId
JOIN resource_type
  ON resource_type.resourceTypeId=resource.resourceTypeId
GROUP BY resource_type.typeName, resource_type.intendedUse
ORDER BY totalRevenue DESC;""",
    """SELECT
    s.serviceName,
    COUNT(rs.requirementId) AS numberOfRequests
FROM service AS s
LEFT JOIN requirement_service AS rs
    ON s.serviceId = rs.serviceId
GROUP BY s.serviceId, s.serviceName
ORDER BY numberOfRequests DESC, s.serviceName;""",
    """SELECT
    rt.typeName,
    m.actionType,
    COUNT(m.logId) AS eventCount
FROM resource_type AS rt
JOIN resource AS r
    ON rt.resourceTypeId = r.resourceTypeId
JOIN resource_maintenance_log AS m
    ON r.resourceId = m.resourceId
GROUP BY rt.resourceTypeId, rt.typeName, m.actionType
ORDER BY eventCount DESC, rt.typeName;""",
    """SELECT
    rt.typeName,
    u.metricType,
    u.unit,
    SUM(u.quantity) AS totalActualUsage
FROM usage_record AS u
JOIN resource_assignment AS ra
    ON u.assignmentId = ra.assignmentId
JOIN resource AS r
    ON ra.resourceId = r.resourceId
JOIN resource_type AS rt
    ON r.resourceTypeId = rt.resourceTypeId
WHERE u.recordType = 'actual'
GROUP BY
    rt.resourceTypeId,
    rt.typeName,
    u.metricType,
    u.unit
ORDER BY u.metricType, u.unit, totalActualUsage DESC;""",
]




# Home dashboard: business totals and highlights from existing reports.
@app.route('/')
def home():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM reservation")
    reservations = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM resource")
    resources = cursor.fetchone()[0]
    cursor.execute("SELECT SUM(amount) FROM charge")
    charges = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM client")
    clients = cursor.fetchone()[0]

    # Reuse original reports for the dashboard highlights.
    cursor.execute(queries[5])
    revenue = cursor.fetchall()[:5]
    cursor.execute(queries[6])
    services = cursor.fetchall()[:5]
    cursor.execute(queries[4])
    incidents = cursor.fetchall()
    incidents = incidents[::-1][:5]
    conn.close()
    return render_template('index.html', report_names=report_names,
                           sections=sections, report_descriptions=report_descriptions,
                           reservations=reservations, resources=resources,
                           charges=charges, clients=clients, revenue=revenue,
                           services=services, incidents=incidents)


# Display a business report using its original SQL query.
@app.route('/report/<int:report_id>')
def report(report_id):
    if report_id < 1 or report_id > len(queries):
        abort(404)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(queries[report_id - 1])  # Lists start at index 0.
    rows = cursor.fetchall()
    columns = []
    for column in cursor.description:
        columns.append(column[0])
    conn.close()

    # Filter the returned records without changing the SQL.
    column = request.args.get('column', columns[0])
    if column not in columns:
        column = columns[0]
    selected = request.args.get('value', '')
    options = []
    for row in rows:
        value = str(row[column])
        if value not in options:
            options.append(value)
    options.sort()

    results = []
    for row in rows:
        if selected == '' or str(row[column]) == selected:
            results.append(row)

    return render_template('results.html', report_names=report_names,
                           sections=sections, report_id=report_id,
                           title=report_names[report_id - 1],
                           description=report_descriptions[report_id - 1],
                           columns=columns, column_labels=column_labels,
                           results=results, column=column, options=options,
                           selected=selected, total_rows=len(rows))


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=True)
